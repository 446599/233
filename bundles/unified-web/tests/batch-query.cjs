const fs=require('fs'),vm=require('vm'),assert=require('assert');
const root=require('path').resolve(__dirname,'..')+'/';
function fn(src,start,end,vars){return vm.runInNewContext(`((${Object.keys(vars).join(',')})=>{${src.slice(src.indexOf(start),src.indexOf(end,src.indexOf(start)))};return ${start.match(/function\s+(\w+)/)[1]}})`,{})(...Object.values(vars))}
const material=fs.readFileSync(root+'material.js','utf8');
const calls=[];
async function scenario(name,data,fail,lastBatch,fallback){
 const ctx={api:async()=>{if(fail)throw Error('query offline');return data}};
 const batch=async(op,payload)=>{calls.push([op,payload]);return fallback};
 const f=fn(material,'async function readTasks()', '\n  async function refresh()', {ctx,lastBatch,batch});
 try{const value=await f();console.log(JSON.stringify({name,result:value}));return value}catch(e){console.log(JSON.stringify({name,error:e.message}));return e.message}
}
(async()=>{
 assert.equal(await scenario('missing tasks, no batch', {result:{status:{ace:{}}}},false,'',{}),'任务状态未知');
 assert.equal(await scenario('invalid tasks, no batch',{result:{status:{ace:{material_batch_tasks:{}}}}},false,'',{}),'任务状态未知');
 assert.deepStrictEqual(JSON.parse(JSON.stringify(await scenario('valid empty tasks',{result:{status:{ace:{material_batch_tasks:[]}}}},false,'',{}))),[]);
 assert.deepStrictEqual(JSON.parse(JSON.stringify(await scenario('missing tasks with batch',{result:{status:{ace:{}}}},false,'B',{tasks:[{id:'T',state:'native'}]}))),[{id:'T',state:'native'}]);
 assert.equal(await scenario('query error, no batch',{},true,'',{}),'query offline');
 assert.deepStrictEqual(JSON.parse(JSON.stringify(await scenario('query error with batch',{},true,'B',{tasks:[{id:'T',state:'native'}]}))),[{id:'T',state:'native'}]);
 assert.equal(await scenario('fallback invalid',{},true,'B',{}),'任务状态未知');
 const consoleSrc=fs.readFileSync(root+'console.js','utf8');
 const err=fn(consoleSrc,'function errorText(data)', '\nfunction accessToken()', {});
 for(const x of [{detail:'slot conflict'},{error:{message:'rejected'}},{detail:'{"message":"bad settings"}'},{detail:'Internal Server Error'}]) console.log('errorText',JSON.stringify(x),'=>',JSON.stringify(err(x)));
 console.log('PASS actual readTasks + errorText handlers');
})().catch(e=>{console.error(e);process.exit(1)});
