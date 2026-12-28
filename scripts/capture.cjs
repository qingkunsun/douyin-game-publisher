const {chromium}=require('playwright')
;(async()=>{
const [url,out,actions]=process.argv.slice(2)
const b=await chromium.launch({channel:'msedge'})
try{
const page=await b.newPage({viewport:{width:390,height:844},hasTouch:true})
page.setDefaultTimeout(5000)
const errors=[]
page.on('pageerror',e=>errors.push(e.message))
const res=await page.goto(url,{waitUntil:'domcontentloaded',timeout:15000})
if(!res?.ok())throw Error('预览无法加载')
let n=0
async function snap(){await page.waitForTimeout(1200);await page.screenshot({path:out+'/'+String(++n).padStart(2,'0')+'.png'})}
await page.waitForTimeout(1600)
await snap()
for(const line of actions.split(/\n/).map(x=>x.trim()).filter(Boolean).slice(0,20)){
 if(/^\d+[,， ]\s*\d+$/.test(line))await page.mouse.click(...line.split(/[,， ]\s*/).map(Number))
 else if(/^wait \d+$/.test(line))await page.waitForTimeout(Math.min(5000,+line.slice(5)))
 else await page.getByText(line,{exact:true}).first().click()
 await snap()
}
if(errors.length)throw Error(errors.join('\n'))
}finally{await b.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1})