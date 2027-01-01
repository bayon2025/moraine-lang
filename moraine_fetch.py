"""Explicit HTTPS fetch of signed offline repository snapshots. No proxy/redirect discovery."""
import contextlib
import http.client
import ipaddress
from pathlib import Path
import re
import signal
import socket
import ssl
import sys
import tempfile
import time
from urllib.parse import urlsplit

from moraine_packages import canonical, decode_json, digest, require, safe_read
from moraine_registry import (INDEX, SIGNATURE, MAX_INDEX, active, check_floor, index_shape,
                              import_snapshot, trust_file, verify_signature)
from moraine_resolve import entry, MAX_CACHE_BYTES
from moraine_archive import MAX_ARCHIVE

MAX_CA=262144
MAX_SECONDS=60
OFFICIAL_SECONDS=180
OFFICIAL_SITE='https://bayon2025.github.io/moraine-lang'
IO_TIMEOUT=12

class FetchDeadline(TimeoutError):
    """The outer alarm must never be consumed as a retryable socket timeout."""


def origin(url,allow_loopback,ca):
    require(isinstance(url,str) and len(url)<=2048 and url.isascii() and
            not any(ord(c)<=32 or ord(c)>=127 for c in url),'invalid HTTPS URL')
    parsed=urlsplit(url)
    require(parsed.scheme=='https' and parsed.netloc and not parsed.username and not parsed.password and
            '@' not in parsed.netloc and not parsed.query and not parsed.fragment and
            '?' not in url and '#' not in url,'explicit HTTPS base URL without credentials/query/fragment required')
    host=parsed.hostname
    require(host is not None and len(host)<=253 and re.fullmatch(r'[a-z0-9.-]+',host) and
            all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',part) for part in host.split('.')),
            'invalid IPv4/DNS HTTPS host')
    require(re.fullmatch(r'[A-Za-z0-9.-]+(?::[0-9]{1,5})?',parsed.netloc),'invalid HTTPS authority')
    port=parsed.port if parsed.port is not None else 443;require(1<=port<=65535,'invalid HTTPS port')
    # Restrict base path to literal canonical segments; never resolve URL supplied by server.
    path=parsed.path
    require(not path or path=='/' or re.fullmatch(r'/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+/?',path),
            'HTTPS base path must contain only literal ASCII segments')
    ip=None
    try:ip=ipaddress.ip_address(host)
    except ValueError:pass
    if allow_loopback:
        require(host=='127.0.0.1' and ca is not None,'loopback requires literal 127.0.0.1 and explicit CA file')
    else:
        if ip is not None:require(ip.version==4 and public_ip(ip),'non-public IPv4 HTTPS source refused')
        else:require('.' in host,'public DNS hostname required')
    return host,port,path.rstrip('/')+'/'


@contextlib.contextmanager
def wall_deadline(seconds):
    # CLI runs in main thread. SIGALRM interrupts blocking DNS/TLS/read where OS permits.
    require(not signal.getitimer(signal.ITIMER_REAL)[0],'fetch cannot replace an existing process alarm')
    old=signal.getsignal(signal.SIGALRM)
    def expired(signum,frame):raise FetchDeadline('repository fetch exceeded overall deadline')
    signal.signal(signal.SIGALRM,expired);signal.setitimer(signal.ITIMER_REAL,seconds)
    try:yield
    finally:signal.setitimer(signal.ITIMER_REAL,0);signal.signal(signal.SIGALRM,old)


def public_ip(ip):
    return ip.is_global and not ip.is_multicast and not ip.is_reserved and not ip.is_unspecified and not ip.is_loopback and not ip.is_link_local

def pin_ipv4(host,port,allow_loopback,public_fallback=None):
    return pinned_addresses(host,port,allow_loopback,public_fallback)[0]

def pinned_addresses(host,port,allow_loopback,public_fallback=None):
    # Resolve once and validate every candidate; connect only to checked sockaddr, preserving TLS SNI.
    answers=socket.getaddrinfo(host,port,socket.AF_INET,socket.SOCK_STREAM, socket.IPPROTO_TCP)
    require(1<=len(answers)<=32,'HTTPS DNS result count outside limit')
    # Never dial synthetic DNS results. A pinned site can supply its real public
    # address for this specific condition. Mixed/private results still fail.
    if public_fallback and not allow_loopback:
        synthetic=ipaddress.ip_network("198.18.0.0/15")
        if all(ipaddress.IPv4Address(a[4][0]) in synthetic for a in answers):
            ip=ipaddress.IPv4Address(public_fallback)
            require(public_ip(ip),'non-public HTTPS fallback refused')
            return [(socket.AF_INET,socket.SOCK_STREAM,socket.IPPROTO_TCP,(str(ip),port))]
    checked=[]
    for family,kind,proto,_,address in answers:
        ip=ipaddress.IPv4Address(address[0])
        require(str(ip)=='127.0.0.1' if allow_loopback else public_ip(ip),
                'HTTPS DNS resolved to non-public/private address')
        checked.append((family,kind,proto,address))
    return list(dict.fromkeys(checked))


def tls_context(ca):
    if ca is None:
        ctx=ssl.create_default_context()
        # Some python.org macOS installs have no OpenSSL CA store until the
        # optional certificate setup step. Respect explicitly configured stores.
        import os
        if (sys.platform=="darwin" and not ctx.cert_store_stats()["x509_ca"]
                and not ({"SSL_CERT_FILE","SSL_CERT_DIR"} & os.environ.keys())
                and not ssl.get_default_verify_paths().capath and Path("/etc/ssl/cert.pem").is_file()):
            ctx.load_verify_locations(cafile="/etc/ssl/cert.pem")
    else:
        data=safe_read(ca.parent,ca.name,MAX_CA)
        ctx=ssl.create_default_context(cadata=data.decode('ascii'))
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    require(ctx.check_hostname and ctx.verify_mode==ssl.CERT_REQUIRED,'TLS verification unavailable')
    return ctx


class Fetcher:
    def __init__(self,host,port,path,pinned,context):
        self.host=host;self.port=port;self.path=path;self.pinned=pinned;self.context=context
        self.alternates=[]
        self.connection=None
        self.remaining=MAX_CACHE_BYTES+MAX_INDEX+64
    @classmethod
    def for_origin(cls,host,port,path,allow_loopback,public_fallback,context):
        addresses=pinned_addresses(host,port,allow_loopback,public_fallback)
        official=host==urlsplit(OFFICIAL_SITE).hostname and port==443 and not allow_loopback
        if official and public_fallback:
            # Prefer the known Pages address only when already present in the validated set.
            addresses.sort(key=lambda a:a[3][0]!=public_fallback)
        client=cls(host,port,path,addresses[0],context)
        if official:client.alternates=addresses[1:]
        return client
    def get(self,name,limit):
        require(name in (INDEX,SIGNATURE) or re.fullmatch(r'[0-9a-f]{64}\.morpkg',name),'unapproved download path')
        return self._get(name,limit,'Moraine-registry/0.49')
    def _get(self,name,limit,user_agent):
        # One fresh connection on transient failure, under the original alarm.
        try:
            return self._once(name,limit,user_agent)
        except FetchDeadline:
            raise
        except (TimeoutError,http.client.RemoteDisconnected,ConnectionResetError,BrokenPipeError,ssl.SSLEOFError):
            self.close()
            if self.alternates:
                self.alternates.append(self.pinned)
                self.pinned=self.alternates.pop(0)
            return self._once(name,limit,user_agent)
    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection=None
    def _connect(self):
        conn=http.client.HTTPSConnection(self.host,self.port,timeout=IO_TIMEOUT,context=self.context)
        family,kind,proto,address=self.pinned
        def connect(_destination,timeout,source_address=None):
            sock=socket.socket(family,kind,proto);sock.settimeout(timeout)
            try:sock.connect(address);return sock
            except BaseException:sock.close();raise
        conn._create_connection=connect
        return conn
    def _once(self,name,limit,user_agent):
        require(re.fullmatch(r'[A-Za-z0-9_.-]+',name) and name not in ('.','..'),'unapproved download path')
        if self.connection is None:self.connection=self._connect()
        conn=self.connection
        try:
            conn.request('GET',self.path+name,headers={'Accept-Encoding':'identity','User-Agent':user_agent})
            response=conn.getresponse()
            require(response.status==200,'HTTPS repository response must be 200 (redirects refused): '+str(response.status))
            headers=response.headers
            require(not headers.get_all('Transfer-Encoding') and not headers.get_all('Content-Encoding'),
                    'repository response transfer/content encoding refused')
            lengths=headers.get_all('Content-Length') or []
            require(len(lengths)==1 and re.fullmatch(r'[0-9]{1,10}',lengths[0]),'repository response requires one exact Content-Length')
            size=int(lengths[0]);require(0<size<=limit and size<=self.remaining,'repository response exceeds size limit')
            data=bytearray()
            while len(data)<size:
                chunk=response.read1(min(65536,size-len(data)))
                require(bool(chunk),'truncated HTTPS repository response')
                data.extend(chunk)
            require(len(data)==size,'repository response size mismatch')
            self.remaining-=size
            return bytes(data)
        except BaseException:
            self.close()
            raise


def fetch(url,trust_path,cache,ca=None,allow_loopback=False,*,public_fallback=None):
    # Validate trust and target before any network request.
    trust,der=trust_file(trust_path);active(trust)
    host,port,path=origin(url,allow_loopback,ca);context=tls_context(ca)
    with tempfile.TemporaryDirectory(prefix='moraine-https-fetch-') as td:
        stage=Path(td)/'snapshot';stage.mkdir()
        seconds=OFFICIAL_SECONDS if url==OFFICIAL_SITE+"/registry" else MAX_SECONDS
        with wall_deadline(seconds), contextlib.closing(Fetcher.for_origin(
                host,port,path,allow_loopback,public_fallback,context)) as client:
            raw=client.get(INDEX,MAX_INDEX);sig=client.get(SIGNATURE,64)
            index=decode_json(raw);index_shape(index)
            require(canonical(index)==raw and index['repo']==trust['repo'],'repository index identity or canonical encoding mismatch')
            verify_signature(raw,sig,der)
            require(index['expires']>int(time.time()),'signed repository index expired')
            check_floor(index,raw,trust)
            (stage/INDEX).write_bytes(raw);(stage/SIGNATURE).write_bytes(sig)
            # Never request package bytes before validating signed index/epoch/floor.
            for row in index['packages']:
                sha=row['archive_sha256'];name=sha+'.morpkg';data=client.get(name,MAX_ARCHIVE)
                require(digest(data)==sha,'downloaded archive SHA-256 mismatch')
                destination=stage/name;destination.write_bytes(data)
                from moraine_registry import record, identity_record
                require(record(entry(destination))==identity_record(row),'downloaded archive content does not match signed index')
        # Import re-verifies everything under the trust lock; no automatic trust, resolution or installation.
        result=import_snapshot(stage,cache,trust_path)
        return {**result,'transport':'https','source':host+':'+str(port)+path}
