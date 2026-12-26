import { chromium, request } from '@playwright/test'
const GATEWAY='http://127.0.0.1:8001'
const email=`probe-${Date.now()}@example.com`
const reg=await request.newContext()
const r=await reg.post(`${GATEWAY}/api/auth/register`,{data:{email,password:'correct-horse-1'}})
const token=(await r.json()).access_token
const browser=await chromium.launch()
const page=await browser.newPage()
page.on('console',m=>console.log('console',m.type(),m.text()))
page.on('pageerror',e=>console.log('pageerror',e.message))
page.on('response',async res=>{ if(res.url().includes('/api/batisse')||res.url().includes('/api/home')) console.log('resp',res.status(),res.url()) })
await page.addInitScript(t=>localStorage.setItem('orvyne_token',t), token)
await page.goto('http://127.0.0.1:5173/batisse')
for(let i=0;i<12;i++){ await page.waitForTimeout(1000); const t=await page.locator('[aria-label="World status"]').innerText().catch(()=>'?'); console.log(i+1,t) }
await browser.close(); await reg.dispose()
