'use strict';
const fs = require('node:fs/promises');
const path = require('node:path');
const defaults = require('./responses.json');

function validate(p) {
  const fail = () => {throw Error('responses.json 无效，请核对字段名、业务码和提示语');};
  if (!p?.fields || !p.success || !p.errors) fail();
  const names = ['code','message','data'].map(k=>p.fields[k]);
  if (names.some(n=>typeof n!=='string'||!/^[A-Za-z_][A-Za-z_0-9]{0,31}$/.test(n)) ||
      new Set(names).size!==3 || Object.keys(p.fields).length!==3) fail();
  const statuses = Object.keys(defaults.errors);
  if (Object.keys(p.errors).length!==statuses.length) fail();
  for (const item of [p.success,...statuses.map(k=>p.errors[k])]) {
    if (!Number.isInteger(item?.code) || item.code<0 || item.code>2147483647 ||
        (item!==p.success && item.code===p.success.code) ||
        typeof item.message!=='string' || !item.message || Buffer.byteLength(item.message)>256 ||
        /[\u0000-\u001f\u007f\ud800-\udfff]/u.test(item.message)) fail();
  }
  return p;
}

async function render(p) {
  const {fields,success,errors}=validate(p);
  const template=await fs.readFile(path.join(__dirname,'response.mor.in'),'utf8');
  const prefix=JSON.stringify({[fields.code]:success.code,[fields.message]:success.message}).slice(0,-1)+',"' + fields.data+'":';
  // Literals are encoded as data, never as executable Moraine expressions.
  const cases=Object.entries(errors).map(([status,row])=>`    if status==${status} {
        if !str_append(message,${JSON.stringify(row.message)}) {return -2;}
        return failure(socket,status,${row.code},borrow message);
    }`).join('\n');
  const values={...fields,prefix:JSON.stringify(prefix),success:success.code,errors:cases};
  return template.replace(/@([a-z]+)@/g,(_,key)=>values[key]);
}

async function readProfile(root) {
  const file=path.join(root,'responses.json');
  const st=await fs.lstat(file);
  if (!st.isFile() || st.size>16384 || st.nlink!==1) throw Error('需要普通的 responses.json 文件（最大 16 KiB）');
  return validate(JSON.parse(await fs.readFile(file,'utf8')));
}

module.exports={render,readProfile,validate};

// Refresh only the known template. Never relock unrelated, unverified source edits.
async function refresh(root,run) {
  const profile=await readProfile(root);
  const body=await render(profile);
  const vendor=path.join(root,'vendor'), web=path.join(vendor,'web');
  const response=path.join(web,'response.mor');
  for(const dir of [vendor,web]) {
    if(!(await fs.lstat(dir)).isDirectory()) throw Error('Web 目录不能使用符号链接');
  }
  if(!(await fs.lstat(response)).isFile()) throw Error('缺少 Web 响应模块');
  if(await fs.readFile(response,'utf8')===body) return profile;
  const files=(await fs.readdir(web)).sort().join(',');
  if(files!=='.moraine-package.json,moraine.json,response.mor,web.mor') throw Error('请先备份并移出 Web 包内的额外文件');
  await run(['project','check','--locked']);
  const lock=path.join(root,'moraine.lock');
  const priorLock=await fs.readFile(lock);
  const stage=await fs.mkdtemp(path.join(root,'.responses-'));
  const source=path.join(stage,'web'), archive=path.join(stage,'web.morpkg');
  const prior=path.join(stage,'previous');
  let keep=false;
  try {
    await fs.mkdir(source);
    for(const name of ['web.mor','moraine.json']) await fs.copyFile(path.join(web,name),path.join(source,name));
    await fs.writeFile(path.join(source,'response.mor'),body);
    await run(['package','pack','--project',source,'-o',archive]);
    await fs.rename(web,prior);
    keep=true;
    try {
      await run(['package','install','--alias','web',archive]);
      await run(['project','lock']);
      await run(['project','check','--locked']);
    } catch (e) {
      try {await fs.rename(web,path.join(stage,'failed'));} catch (err) {if(err.code!=='ENOENT')throw err;}
      await fs.rename(prior,web);
      await fs.writeFile(path.join(stage,'old.lock'),priorLock);
      await fs.rename(path.join(stage,'old.lock'),lock);
      keep=false;
      throw e;
    }
    keep=false;
  } finally {
    if (!keep) await fs.rm(stage,{recursive:true,force:true});
  }
  return profile;
}
module.exports.refresh=refresh;
if (require.main===module) {
  const cli=process.argv[2]||'moraine';
  refresh(process.cwd(),args=>require('node:child_process').execFileSync(cli,args,{stdio:'inherit'}))
    .catch(error=>{console.error(error.message);process.exitCode=1;});
}
