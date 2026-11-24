import fs from 'node:fs'
import path from 'node:path'
let html=fs.readFileSync('dist/index.html','utf8')
html=html.replace(/<script type="module" crossorigin src="([^"]+)"><\/script>/,(_,url)=>'<script type="module">'+fs.readFileSync(path.join('dist',url),'utf8').replace(/<\/script/gi,'<\\/script')+'</script>')
html=html.replace(/<link rel="stylesheet" crossorigin href="([^"]+)">/,(_,url)=>'<style>'+fs.readFileSync(path.join('dist',url),'utf8')+'</style>')
if(html.includes('/assets/'))throw Error('Unbundled assets')
fs.writeFileSync('../app/console.html',html)
