// Explicitly bounded development-only adapter, not a general-purpose proxy.
// The backend stays bound to IPv4 loopback, with its original Origin policy.
import http from 'node:http'

const limit = 8192
const allowedErrors = new Set([400, 403, 404, 405, 408, 409, 413, 415, 417, 431, 503])
const local = new Set(['127.0.0.1', '::ffff:127.0.0.1'])
function reply(res, status, body = '', contentType = 'application/json') {
  if (res.destroyed || res.writableEnded) return
  res.writeHead(status, {
    'Content-Type': contentType, 'Content-Length': Buffer.byteLength(body),
    'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
    Connection: 'close'
  })
  res.end(body)
}

export function recordsBridge({ frontendPort, backendPort }) {
  for (const port of [frontendPort, backendPort]) {
    if (!Number.isInteger(port) || port < 1 || port > 65535) throw new TypeError('invalid port')
  }
  const host = `127.0.0.1:${frontendPort}`
  const origin = `http://${host}`
  return (req, res, next) => {
    const url = req.url || ''
    if (url !== '/api' && !url.startsWith('/api/')) return next()
    const fail = (status) => reply(res, status)
    const method = req.method
    const hdr = req.headers
    if (!local.has(req.socket.remoteAddress) || hdr.host !== host) return fail(403)
    if (hdr.origin !== undefined && hdr.origin !== origin) return fail(403)
    if (hdr['sec-fetch-site'] !== undefined &&
        !['same-origin', 'none'].includes(hdr['sec-fetch-site'])) return fail(403)
    if (!['GET', 'POST', 'PUT', 'DELETE'].includes(method)) return fail(405)
    // Mutations must originate at this exact local UI, never an arbitrary page.
    if (method !== 'GET' && hdr.origin !== origin) return fail(403)
    if (hdr['transfer-encoding'] || hdr['content-encoding'] || hdr.expect) return fail(400)

    const path = url.slice(4)
    const list = /^\/records(?:\?after=[0-9]{1,7})?$/
    const one = /^\/records\/[0-9]{1,7}$/
    if (method === 'GET' ? !list.test(path) && !one.test(path) :
        method === 'POST' ? path !== '/records' : !one.test(path)) return fail(404)

    const hasBody = method === 'POST' || method === 'PUT'
    const rawLength = hdr['content-length']
    if (hasBody && hdr['content-type'] !== 'application/json') return fail(415)
    if (hasBody && (typeof rawLength !== 'string' || !/^[1-9][0-9]*$/.test(rawLength))) return fail(400)
    if (!hasBody && rawLength !== undefined && rawLength !== '0') return fail(400)
    const length = hasBody ? Number(rawLength) : 0
    if (!Number.isSafeInteger(length) || length > limit) return fail(413)
    const chunks = []
    let total = 0, stopped = false
    const timer = setTimeout(() => { stopped = true; fail(408); req.destroy() }, 1500)
    const stop = () => { stopped = true; clearTimeout(timer) }
    req.on('aborted', stop)
    req.on('error', stop)
    req.on('data', chunk => {
      if (stopped) return
      total += chunk.length
      if (total > length || total > limit) { stop(); fail(413); req.destroy(); return }
      chunks.push(chunk)
    })
    req.on('end', () => {
      if (stopped) return
      stop()
      if (total !== length) return fail(400)
      const headers = { Host: `127.0.0.1:${backendPort}`, Connection: 'close' }
      if (hasBody) {
        headers['Content-Type'] = 'application/json'
        headers['Content-Length'] = length
      } else if (method === 'DELETE') headers['Content-Length'] = '0'
      // Do not forward any browser cookies, credentials or unvalidated headers.
      const upstream = http.request({
        host: '127.0.0.1', port: backendPort, method, path, headers, agent: false
      }, response => {
        const parts = []
        let size = 0
        response.on('data', bytes => {
          size += bytes.length
          if (size > limit) { response.destroy(); fail(502); return }
          parts.push(bytes)
        })
        response.on('error', () => fail(502))
        response.on('end', () => {
          const status = response.statusCode
          const body = Buffer.concat(parts)
          if (status === 200 || status === 201) {
            if (response.headers['content-type'] !== 'application/json') return fail(502)
            try { JSON.parse(body.toString('utf8')) } catch { return fail(502) }
            return reply(res, status, body)
          }
          return fail(allowedErrors.has(status) ? status : 502)
        })
      })
      const deadline = setTimeout(() => { fail(504); upstream.destroy() }, 5000)
      const clear = () => clearTimeout(deadline)
      upstream.on('close', clear)
      upstream.on('error', () => fail(502))
      res.on('close', () => { clear(); upstream.destroy() })
      upstream.end(hasBody ? Buffer.concat(chunks) : undefined)
    })
  }
}
