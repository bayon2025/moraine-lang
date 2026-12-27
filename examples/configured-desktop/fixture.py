"""Private synthetic local TLS inputs. Never reads real credentials or contacts a provider."""
import argparse,importlib.util,json,os,pathlib,tempfile,time
source=pathlib.Path(__file__).resolve().parents[1]/'model-client'/'fixture.py'
spec=importlib.util.spec_from_file_location('synthetic_model',source)
model=importlib.util.module_from_spec(spec);spec.loader.exec_module(model)

def write_inputs(directory,port,name):
    root=pathlib.Path(directory).resolve(strict=True)
    if root.stat().st_uid!=os.geteuid() or root.stat().st_mode&0o077:
        raise ValueError('fixture directory must be private and owned by this user')
    if name not in ('fixture-echo','fixture-rate','fixture-error','fixture-malformed','fixture-slow-once','fixture-timeout'):
        raise ValueError('synthetic test model only')
    if not 1<=port<=65535:raise ValueError('invalid fixture port')
    ca=root/'ca.pem';ca.chmod(0o600)
    config=root/'config.json';credential=root/'credential'
    def create(path,body):
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb') as f:f.write(body)
    create(config,json.dumps({'model':name,'port':port,'ca_path':str(ca)},ensure_ascii=False).encode())
    create(credential,model.FIXTURE_BEARER.removeprefix('Bearer ').encode())
    return config,ca,credential

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds',type=int,default=60)
    parser.add_argument('--model',choices=('fixture-echo','fixture-rate','fixture-error','fixture-malformed','fixture-slow-once','fixture-timeout'),default='fixture-echo')
    args=parser.parse_args()
    if not 1<=args.seconds<=120:parser.error('seconds must be 1..120')
    with tempfile.TemporaryDirectory(prefix='moraine-configured-demo-') as directory:
        root=pathlib.Path(directory).resolve();model.certificates(root)
        with model.running(root) as server:
            config,ca,credential=write_inputs(root,server.server_port,args.model)
            print('config='+str(config),flush=True)
            print('ca='+str(ca),flush=True)
            print('credential_file='+str(credential),flush=True)
            time.sleep(args.seconds)
