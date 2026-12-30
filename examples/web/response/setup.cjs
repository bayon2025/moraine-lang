'use strict';
// Only used in a private staging directory, before the project is opened.
const fs = require('node:fs/promises');
const path = require('node:path');
const crypto = require('node:crypto');
const {COPYFILE_EXCL} = require('node:fs').constants;

async function setup(root, run) {
  const stage = await fs.mkdtemp(path.join(path.dirname(root), 'response-'));
  const local = path.join(stage, 'web');
  const archive = path.join(stage, 'web.morpkg');
  const config = path.join(root, 'moraine.json');
  const manifest = JSON.parse(await fs.readFile(config, 'utf8'));
  const web = manifest.dependencies.web;
  const modern = web.version==='0.14.0';
  if (web.path !== 'vendor/web' || (!modern && web.version !== '0.12.0')) throw Error('需要 Web 0.12.0 或 0.14.0 模板');
  const source = await fs.readFile(path.join(root, web.path, 'web.mor'), 'utf8');
  if (crypto.createHash('sha256').update(source).digest('hex') !==
      (modern?'de7803f3fecaec4def83d7442ed6f2f481980751c8a342f073f7d90b0c0c1cae':'5fa35340bf815f8cb8e5a68a922b5aa24d27be82e7b5343e76d090c93af10abc'))
    throw Error('Web 模板内容与已验证版本不同');
  await fs.mkdir(local);
  const profile = require('./profile.cjs');
  await fs.copyFile(path.join(__dirname,'responses.json'),path.join(root,'responses.json'),COPYFILE_EXCL);
  await fs.copyFile(path.join(__dirname,'README.md'),path.join(root,'响应规范.md'),COPYFILE_EXCL);
  await fs.writeFile(path.join(local,'response.mor'),await profile.render(await profile.readProfile(root)));
  let adjusted = 'import replies "response.mor";\n' + source
    .replace(/fn send_error\([^]*?\n\}/, 'fn send_error(socket:i32,status:i32)->i32 {return replies.error(socket,status);}')
    .replace(/fn api_error\([^]*?\n\}/, 'fn api_error(socket:i32,status:i32)->i32 {return replies.error(socket,status);}')
    .replace(/fn send_respond\([^]*?\n\}/, `fn send_respond(socket:i32,status:i32,data:borrow [u8])->i32 {
    let result:i32=replies.success(socket,status,borrow data);
    if result==-2 {return replies.error(socket,503);}
    return result;
}`)
    .replace('str_append(data,"{\\"ok\\":true}")', 'str_append(data,"null")')
    .replaceAll('http.respond_json_error(socket,503,net.deadline(1000))', 'replies.error(socket,503)')
    .replace('if api && (n==-400', 'if (n==-400');
  if (modern) {
    adjusted = adjusted.replace('return raw_json(req.socket,status,borrow data);\n}\n\npub fn get_only',
      'return send_respond(req.socket,status,borrow data);\n}\n\npub fn get_only')
      .replace('let custom:i32=formatted_empty(req.socket,405,true);','let custom:i32=api_error(req.socket,405);');
  } else adjusted=adjusted
    .replace('if req.api {return api_error(req.socket,405);}', 'return api_error(req.socket,405);')
    .replace(/    if net.write_text\(req.socket,"\\r\\nConnection: close[^]*?return 405;\n/, '')
    .replace(/pub fn get_only[^]*?\n\}/, 'pub fn get_only(req:borrow Request)->i32 {return reject_method(borrow req,1);}')
    .replace(/pub fn collection_only[^]*?\n\}/, 'pub fn collection_only(req:borrow Request)->i32 {return reject_method(borrow req,3);}')
    .replace(/pub fn item_only[^]*?\n\}/, 'pub fn item_only(req:borrow Request)->i32 {return reject_method(borrow req,21);}');
  const bindings = [
    ['业务错误', 'status:i32,code:i32,message:borrow [u8]', 'business(req.socket,status,code,borrow message)'],
    ['原始响应', 'status:i32,data:borrow [u8]', 'raw(req.socket,status,borrow data)']
  ].map(([name,args,call]) => `
// ${name}
pub fn zh_${Buffer.from(name).toString('hex')}(req:borrow Request,${args})->i32 {
    let result:i32=replies.${call};
    if result==-2 {return replies.error(req.socket,503);}
    return result;
}
`).join('');
  await fs.writeFile(path.join(local, 'web.mor'), adjusted + bindings);
  const pkg = {version:1,name:'web',package_version:modern?'0.14.1':'0.13.0',entry:'web.mor',capabilities:['heap','net.loopback']};
  await fs.writeFile(path.join(local, 'moraine.json'), JSON.stringify(pkg,null,2)+'\n');
  await run(['package','pack','--project',local,'-o',archive]);
  await fs.rename(path.join(root, web.path),path.join(stage,'original'));
  web.version = pkg.package_version;
  await fs.writeFile(config, JSON.stringify(manifest,null,2)+'\n');
  await run(['package','install','--alias','web',archive]);
  await run(['project','lock']);
  await fs.rm(stage,{recursive:true,force:true});
}
module.exports = {setup};
if (require.main === module) {
  const cli = process.argv[2] || 'moraine';
  setup(process.cwd(),args => require('node:child_process').execFileSync(cli,args,{stdio:'inherit'}))
    .catch(error => {console.error(error.message);process.exitCode=1;});
}
