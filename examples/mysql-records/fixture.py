"""Isolated MySQL 8.x synthetic Unix-socket fixture; never discover or use an existing server."""
import argparse,contextlib,os,pathlib,re,shutil,stat,subprocess,tempfile,time

def installed():
    binary=shutil.which('mysqld')
    if not binary or not shutil.which('mysql_config'):return False
    basedir=pathlib.Path(binary).resolve().parent.parent
    if not (basedir/'bin/mysql').is_file():return False
    r=subprocess.run([binary,'--no-defaults','--version'],capture_output=True,text=True,timeout=10)
    return r.returncode==0 and re.search(r'\bVer 8\.\d+\.\d+\b',r.stdout) is not None

class Fixture:
    def __init__(self,root):
        self.root=pathlib.Path(root).resolve()
        self.data=self.root/'data';self.data.mkdir(mode=0o700)
        self.home=self.root/'home';self.home.mkdir(mode=0o700)
        self.temp=self.root/'temp';self.temp.mkdir(mode=0o700)
        self.sock=self.root/'fixture.sock'
        self.pidfile=self.root/'mysqld.pid'
        if len(os.fsencode(self.sock))>=104:raise ValueError('fixture socket path too long')
        self.server=pathlib.Path(shutil.which('mysqld')).resolve()
        self.base=self.server.parent.parent;self.mysql=self.base/'bin/mysql'
        self.env={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','HOME':str(self.home),'TMPDIR':str(self.temp),'LC_ALL':'C','MYSQL_TEST_LOGIN_FILE':str(self.home/'isolated-login.cnf')}
        self.proc=None
    def options(self):
        return ['--no-defaults',f'--basedir={self.base}',f'--datadir={self.data}','--skip-networking','--mysqlx=OFF','--skip-log-bin']
    def init(self):
        subprocess.run([self.server,*self.options(),'--initialize-insecure',f'--log-error={self.root/"init.log"}'],env=self.env,cwd=self.root,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,check=True,timeout=90)
    def query(self,sql,code=0):
        # Absolute fixture Unix socket and explicit local root, no config/env, no TCP.
        # Oracle 8.0.41 lacks --no-login-paths; isolated HOME and MYSQL_TEST_LOGIN_FILE exclude login defaults.
        st=self.sock.lstat()
        if not stat.S_ISSOCK(st.st_mode) or st.st_uid!=os.geteuid():raise RuntimeError('unexpected fixture socket')
        r=subprocess.run([self.mysql,'--no-defaults','--default-character-set=utf8mb4','--protocol=SOCKET',f'--socket={self.sock}','--user=root','--skip-password','--batch','--raw','--skip-column-names','--connect-timeout=2','--execute',sql],
                         cwd=self.root,env=self.env,capture_output=True,timeout=8)
        if r.returncode!=code:raise RuntimeError('fixture SQL failed: '+r.stderr.decode(errors='replace'))
        return r.stdout
    def start(self):
        if self.proc is not None:raise RuntimeError('fixture already started')
        if self.sock.exists() or self.sock.is_symlink():raise RuntimeError('unexpected prior socket')
        argv=[self.server,*self.options(),f'--socket={self.sock}',f'--pid-file={self.pidfile}',f'--log-error={self.root/"server.log"}',f'--tmpdir={self.temp}',
              '--innodb-buffer-pool-size=32M','--max-connections=12','--performance-schema=OFF','--skip-name-resolve','--secure-file-priv=NULL','--local-infile=OFF','--event-scheduler=OFF']
        self.proc=subprocess.Popen(argv,cwd=self.root,env=self.env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            stop=time.monotonic()+60
            while time.monotonic()<stop:
                if self.proc.poll() is not None:raise RuntimeError('fixture exited: '+(self.root/'server.log').read_text(errors='replace')[-4000:])
                if self.sock.exists():
                    try:ready=self.query('SELECT @@socket,@@datadir,@@skip_networking')
                    except (OSError,RuntimeError,subprocess.TimeoutExpired):time.sleep(.2);continue
                    fields=ready.decode().strip().split('\t')
                    if fields!=[str(self.sock),str(self.data)+'/', '1']:raise RuntimeError('fixture identity or networking mismatch')
                    if self.query("SELECT COUNT(*) FROM information_schema.plugins WHERE plugin_name='mysqlx' AND plugin_status='ACTIVE'")!=b'0\n':
                        raise RuntimeError('mysqlx unexpectedly active')
                    # Verify actual listening TCP sockets for this exact newly started pid, if lsof available.
                    if pathlib.Path('/usr/sbin/lsof').is_file():
                        check=subprocess.run(['/usr/sbin/lsof','-nP','-a','-p',str(self.proc.pid),'-iTCP','-sTCP:LISTEN'],capture_output=True,timeout=5)
                        if check.returncode==0 and check.stdout:raise RuntimeError('fixture unexpectedly listening TCP')
                    return
                time.sleep(.2)
            raise RuntimeError('fixture ready timeout')
        except BaseException:
            self.stop();raise
    def bootstrap(self):
        self.query("""CREATE DATABASE moraine_fixture CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;
CREATE TABLE moraine_fixture.records(id INT PRIMARY KEY,value INT NOT NULL,label VARCHAR(1024) NOT NULL,optional VARCHAR(64) NULL);
CREATE TABLE moraine_fixture.limits_table(id INT PRIMARY KEY,value BIGINT NOT NULL,label TEXT NULL);
INSERT INTO moraine_fixture.limits_table VALUES(1,2147483648,'x');
CREATE USER 'moraine_fixture'@'localhost' IDENTIFIED BY 'fixture-pass-92';
GRANT SELECT,INSERT,UPDATE,DELETE ON moraine_fixture.* TO 'moraine_fixture'@'localhost';""")
    def stop(self):
        if self.proc is None:return
        proc=self.proc
        if proc.poll() is None:
            proc.terminate()
            try:proc.wait(timeout=30)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=10)
        self.proc=None

@contextlib.contextmanager
def running():
    if not installed():raise RuntimeError('requires already installed Oracle MySQL 8.x server and client development tools')
    with tempfile.TemporaryDirectory(prefix='mor-mysql-',dir='/tmp') as directory:
        root=pathlib.Path(directory).resolve()
        fixture=Fixture(root)
        try:
            fixture.init();fixture.start();fixture.bootstrap();yield fixture
        finally:fixture.stop()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--seconds',type=int,default=60);args=p.parse_args()
    if not 1<=args.seconds<=120:p.error('seconds must be 1–120')
    with running() as f:
        print('socket='+str(f.sock),flush=True)
        time.sleep(args.seconds)
