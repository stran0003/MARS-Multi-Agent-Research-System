import{r as a,a as c,j as t}from"./index-CeYStnuW.js";const l=`<style>\r
:root{--bg:#f5f6f8;--panel:#fff;--line:#dde1e8;--fg:#1a1d23;--mut:#6a7180;--faint:#eef0f4;\r
--src:#0e7490;--ins:#1d4ed8;--pipe:#b45309;--s1:#c2410c;--s2:#6d28d9;--tool:#64748b;--ok:#15803d;--bad:#b91c1c;--hl:#fff3c4;\r
--m-strong:#4338ca;--m-fast:#0f766e;--m-coder:#be185d;--m-judge:#a16207;--m-prog:#64748b;--m-human:#15803d;\r
--a-lead:#4338ca;--a-prop:#c2410c;--a-rev:#be123c;--a-coder:#be185d;--a-dec:#6d28d9;--k-contract:#1d4ed8;--k-mem:#7c3aed;--k-msg:#3b82f6;--k-mat:#b45309;--k-lit:#0e7490;--k-note:#0ea5e9;--k-role:#64748b;--k-schema:#cbd5e1;--k-fix:#60a5fa;--k-code:#0369a1;--k-skill:#92400e;--k-lib:#ca8a04;--c-long:#b45309;--c-short:#7c3aed;--c-run:#1d4ed8;--c-temp:#15803d}\r
@media (prefers-color-scheme:dark){:root{--bg:#0e1116;--panel:#151a22;--line:#283040;--fg:#e5e8ee;--mut:#8b95a7;--faint:#1b2130;\r
--src:#22d3ee;--ins:#60a5fa;--pipe:#fbbf24;--s1:#fb923c;--s2:#a78bfa;--tool:#94a3b8;--ok:#4ade80;--bad:#f87171;--hl:#3d3413;\r
--m-strong:#818cf8;--m-fast:#2dd4bf;--m-coder:#f472b6;--m-judge:#facc15;--m-prog:#94a3b8;--m-human:#4ade80;\r
--a-lead:#818cf8;--a-prop:#fb923c;--a-rev:#fb7185;--a-coder:#f472b6;--a-dec:#a78bfa;--k-contract:#60a5fa;--k-mem:#a78bfa;--k-msg:#93c5fd;--k-mat:#fbbf24;--k-lit:#22d3ee;--k-note:#7dd3fc;--k-role:#94a3b8;--k-schema:#475569;--k-fix:#bfdbfe;--k-code:#38bdf8;--k-skill:#d6a36b;--k-lib:#facc15;--c-long:#fbbf24;--c-short:#a78bfa;--c-run:#60a5fa;--c-temp:#4ade80}}\r
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.55 -apple-system,"PingFang SC","Helvetica Neue",sans-serif}\r
header{position:sticky;top:0;z-index:5;display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:10px 20px;background:var(--bg);border-bottom:1px solid var(--line)}\r
header h1{font-size:16px;font-weight:600;margin:0 8px 0 0;letter-spacing:.3px}header .sp{flex:1}\r
select,button{font:inherit;font-size:13px;color:var(--fg);background:var(--panel);border:1px solid var(--line);border-radius:7px;padding:4px 10px;cursor:pointer}\r
button.on{border-color:var(--ins);color:var(--ins)}\r
a{color:var(--ins)}.mut{color:var(--mut);font-size:12.5px}\r
.wrap{padding:14px 20px 40px;max-width:2200px;margin:0 auto}\r
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px}\r
#stage{padding:8px 10px 2px;overflow-x:auto}#stage svg{display:block;width:100%;min-width:2200px;height:auto}\r
.status{display:flex;align-items:center;gap:10px;padding:8px 14px;border-top:1px solid var(--line);font-size:13px;min-height:40px;flex-wrap:wrap}\r
.phase{font-size:12px;padding:1px 8px;border-radius:9px;border:1px solid var(--ins);color:var(--ins)}.dot{width:8px;height:8px;border-radius:50%;background:var(--mut);flex:none}.dot.live{background:var(--ok);animation:blink 1.2s infinite}\r
@keyframes blink{50%{opacity:.25}}\r
#tl{padding:6px 10px 2px}#tl svg{display:block;width:100%;height:66px}.tlcap{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;font-size:11.5px;color:var(--mut);padding:2px 12px 0}\r
.legend{display:flex;gap:16px;flex-wrap:wrap;padding:2px 14px 10px;font-size:12px;color:var(--mut)}.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px;vertical-align:-1px}\r
.grid{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:14px;margin-top:14px}\r
.pane{padding:14px 16px;min-height:200px}.pane:empty{display:none}#asm:empty{display:none}#asm{margin-top:12px}.asm{display:flex;gap:6px;align-items:flex-end}.asm .grp{min-width:0;display:flex;flex-direction:column;gap:3px}.asm .gl{font-size:11.5px;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;border-top:2px solid var(--line);padding-top:3px}.asm .bl{display:flex;gap:1px;height:34px}.asm .bl i{min-width:3px;border-radius:2px;cursor:pointer;box-sizing:border-box}.asm .bl i:hover{outline:2px solid var(--fg)}.asm .arrow{color:var(--mut);align-self:center;padding-top:16px}#right table td:nth-child(-n+3),#right table th{white-space:nowrap}.pane h3{margin:0 0 2px;font-size:15px}.pane h4{margin:14px 0 6px;font-size:12.5px;color:var(--mut);font-weight:600}\r
.pane p{margin:4px 0}.kv{display:grid;grid-template-columns:88px 1fr;gap:2px 10px;font-size:13px}.kv b{font-weight:500;color:var(--mut)}\r
.chips span{display:inline-block;font-size:12px;padding:1px 8px;margin:0 6px 6px 0;border-radius:10px;border:1px solid var(--line);cursor:pointer}.chips span:hover{border-color:var(--ins)}\r
.list div{padding:4px 0;border-bottom:1px dashed var(--line);font-size:12.5px;cursor:pointer}.list div:hover{color:var(--ins)}\r
.path{font:11.5px ui-monospace,Menlo,monospace;color:var(--mut);word-break:break-all}\r
.tag{display:inline-block;font-size:11px;padding:0 6px;border-radius:9px;border:1px solid var(--line);margin-left:5px;color:var(--mut)}.tag.e{color:var(--ins);border-color:var(--ins)}\r
details{border:1px solid var(--line);border-radius:8px;margin:7px 0;background:var(--panel)}summary{cursor:pointer;padding:6px 10px;font-size:13px}\r
pre{font:11.5px/1.55 ui-monospace,Menlo,monospace;white-space:pre-wrap;word-break:break-word;margin:0;padding:8px 10px;max-height:460px;overflow:auto;border-top:1px solid var(--line);background:var(--faint)}\r
pre .ln{color:var(--mut);display:inline-block;width:36px;user-select:none}pre .hl{background:var(--hl)}pre .at{background:var(--hl);outline:1px solid var(--pipe)}\r
table{border-collapse:collapse;width:100%;font-size:12px}td,th{text-align:left;padding:3px 6px;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--mut);font-weight:500}\r
.pipe-ops{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;font-size:12.5px}.pipe-ops .n{font-variant-numeric:tabular-nums}\r
svg text{font-family:-apple-system,"PingFang SC",sans-serif}\r
.chip,.stg,.nd{cursor:pointer}.chip rect,.stg rect,.nd rect{transition:fill-opacity .25s,stroke-opacity .25s,stroke-width .25s}\r
.edge{fill:none;stroke:var(--line);stroke-width:1.2}.edge.on{stroke:var(--pipe);stroke-width:1.6;stroke-dasharray:5 5;animation:flow .6s linear infinite}\r
@keyframes flow{to{stroke-dashoffset:-20}}\r
.fb{fill:none;stroke:var(--mut);stroke-width:1;opacity:.6}.loop{fill:none;stroke-width:1.1;opacity:.85}\r
.lbl{font-size:11.5px;fill:var(--mut)}.ttl{font-size:13.5px;font-weight:600;fill:var(--fg)}tspan.en{font-weight:500;opacity:.8}text.en{fill:var(--mut)}.sub{font-size:11.5px;fill:var(--mut)}.lit .sub,.lit .badge{fill:var(--fg)}\r
.badge{font-size:11px;font-weight:600}.agent{font-size:11.5px;fill:var(--mut)}.glbl{font-size:12px;font-weight:600}.mainb{font-size:10.5px;font-weight:700}\r
.roster{padding:4px 14px 12px}.roster table{font-size:12.5px}.roster td:first-child{white-space:nowrap;font-weight:600}.roster tr{cursor:pointer}.roster tr:hover td{background:var(--faint)}.tband{font-size:10px;font-weight:600}.pill{font-size:10.5px;font-weight:600}.pulse{animation:pulse 1.1s ease-out infinite}@keyframes pulse{0%{stroke-opacity:.9;stroke-width:2}100%{stroke-opacity:0;stroke-width:14}}\r
@media (prefers-reduced-motion:reduce){.edge.on,.pulse,.dot.live{animation:none}}\r
@media (max-width:980px){.grid{grid-template-columns:1fr}}\r
body.embed header h1,body.embed header label,body.embed header a{display:none}\r
`,p=`const NS='http://www.w3.org/2000/svg';let CORE='';\r
const $=s=>document.querySelector(s),el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};\r
const sv=(t,a={},p)=>{const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);if(p)p.append(e);return e};\r
const esc=s=>String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));\r
const fmt=n=>n==null?'—':Number(n).toLocaleString('en-US'),kc=n=>n==null?'—':(n>=1000?(n/1000).toFixed(1)+'k':String(n));\r
const css=v=>getComputedStyle(document.documentElement).getPropertyValue(v).trim();\r
const when=ts=>new Date(ts*1000).toLocaleString('zh-CN',{hour12:false});\r
\r
// ---------- 布局 ----------\r
const DY=278,PL=52,D1=DY+PL,D2=DY+2*PL,W=2540,H=880+D2,AT=128,AB=424,OT=AB+40;   // PL：每排卡片上方留给产物框的一行；D1、D2 是 Step 1、Step 2 的纵向偏移   // OT：编排区的上沿，和上面的记忆区留出间距\r
// 第一排：文字材料，从左到右按"多久变一次"分区。[id,名称,去向,分区]  去向 E=作为条目进草稿 R=填进角色模板 S=系统自带，直接进成稿\r
const ZONES=[['run','即时上下文 Run Context · 本次运行，跑完就结束','--c-run'],['acc','Memory · 累积 Accumulated','--c-short'],['long','Memory · 长期 Long-term，运行不改它','--c-long'],['sys','系统自带 Built-in · 所有项目一样','--k-role']];\r
const FXX=640;   // 成稿从拼接框底部出来的位置\r
const CHIPS=[['contract','研究目标与约束','E','run'],['userprop','用户方案','R','run'],['baseline','基线实测','R','run'],['literature','外部文献','E','run'],['artifacts','各步产物','E','run'],['notes','路线留言','E','run'],\r
 ['memory','实验记忆','E','acc'],['project','项目设置与说明','R','long'],['material','背景资料','E','long'],['skills','技能','E','long'],['memlib','记忆库','E','long'],\r
 ['kernel','角色模板','S','sys'],['schema','产物格式','S','sys'],['ctool','编码工具提示词','S','sys']];\r
const AL=s=>({inline:'kernel',prompts:'project'})[s]||s,PARTNER={kernel:'inline',project:'prompts'};   // 合并显示的来源\r
const nsrc=o=>{const r={};Object.entries(o||{}).forEach(([k,v])=>{k=AL(k);if(r[k]==null)r[k]=v});return r};\r
const CHIPCOL={contract:'--k-contract',userprop:'--k-contract',baseline:'--k-msg',literature:'--k-lit',artifacts:'--k-msg',notes:'--k-note',memory:'--k-mem',project:'--k-skill',material:'--k-mat',skills:'--k-skill',memlib:'--k-lib',kernel:'--k-role',schema:'--k-schema',ctool:'--k-role'};\r
const SECOND={contract:1,material:1,notes:1,literature:1,artifacts:1};   // 除了作为条目进草稿，还有内容被填进角色模板的来源\r
// 每个环节的英文名：c: 来源  p: 拼接步骤  n: 环节  o: 产物\r
const EN={'c:contract':'Goal & Constraints','c:userprop':'User Proposal','c:baseline':'Baseline Results','c:literature':'Literature','c:artifacts':'Step Artifacts','c:notes':'Route Notes',\r
 'c:memory':'Experiment Memory','c:project':'Project Settings','c:material':'Background Materials','c:skills':'Skills','c:memlib':'Memory Library',\r
 'c:kernel':'Role Templates','c:schema':'Output Schemas','c:ctool':'Coding Tool Prompt',\r
 'p:collect':'Collect','p:budget':'Budget','p:rank':'Rank & Summarize','p:render':'Render',\r
 'n:discuss':'Pre-run Discussion','n:start':'Start','n:analyze':'Analyze','n:research':'Research','n:rtools':'Search & Verify','n:propose':'Propose',\r
 'n:critique':'Critique','n:revise':'Revise','n:judge':'Predict & Judge','n:pretest':'Pretest','n:approval':'Route Approval','n:refine':'Refine','n:rq':'Research Questions',\r
 'n:coder':'Coding','n:ctools':'Tool Calls','n:checks':'Check Gate','n:pretrain':'Pre-train Check','n:evaluate':'Evaluate','n:decide':'Decide',\r
 'n:change':'Next Change','n:distill':'Memory Consolidation','n:finish':'Confirm Conclusion',\r
 'o:minutes':'Discussion Minutes','o:analysis':'Analysis & Directions','o:cards':'Evidence Cards','o:proposals':'Proposals','o:critiques':'Critiques','o:revisions':'Revisions',\r
 'o:ranking':'Predictions & Ranking','o:pretestres':'Pretest Results','o:handoff':'Handoff Package','o:diff':'Code Changes','o:checkres':'Check Results',\r
 'o:pretrainres':'Pre-train Report','o:readings':'Eval Readings','o:decision':'Decision Record','o:nextchange':'Next Change','o:insights':'Insights','o:report':'Conclusion & Report'};\r
const enOf=id=>EN['n:'+id]||EN['c:'+id]||EN['p:'+id]||EN['o:'+id]||'';\r
const bi=(zh,id)=>enOf(id)?\`\${zh} · \${enOf(id)}\`:zh;\r
// 第二层：上下文拼接，只有这四个程序动作，全程不调模型\r
const STAGES=[['collect','① 收集','从上面各区取候选条目'],['budget','② 算预算','按模型与运行配置'],['rank','③ 排序与摘要','按相关度 · 全文→摘要→索引'],['render','④ 填进角色模板','再接上产物格式，拼成上下文']];\r
const S1=[['discuss','研究前讨论','主控 Director · 多轮，用工具',['strong'],'agent'],['start','启动','你：确认研究目标与约束、点开始',['human'],'human'],['analyze','分析','Analyze Agent',['strong'],'agent'],['research','外部调研','筛选来源 · 写证据卡',['fast'],'agent'],\r
 ['rtools','检索与核验','程序工具',['prog'],'tool'],['propose','独立提案','Proposer Agent ×N',['strong'],'agent'],['critique','质询','Reviewer + Proposer(peer)',['strong','fast'],'agent'],\r
 ['revise','修订','Proposer Agent ×N',['strong'],'agent'],['judge','预测与评判','独立评委 · 预测 / 打分',['strong','fast'],'agent'],['pretest','小测','Coder 实现 · 程序预筛',['coder','prog'],'tool'],['approval','路线审批','按运行配置选路线',[],'step']];\r
const RF=['refine','方案细化','Analyze Agent · 你给方案时',['strong'],'agent'];\r
const S2=[['coder','编码','Coder Agent · 多轮，自己用工具',['coder'],'agent'],['ctools','工具调用','程序工具 · Coder 自主调用',['prog'],'tool'],['checks','检查门','程序工具 · scope / resource',['prog'],'tool'],['pretrain','预训练检查','核对改动与方案是否一致',['fast'],'agent'],['evaluate','评测','程序工具 · 预筛 / 筛选 / 确认 / 复验',['prog'],'tool'],\r
 ['decide','决策','Decision Agent',['strong'],'agent'],['change','生成改动','Decision Agent',['strong'],'agent'],['distill','记忆整理','程序 · 旧运行为 LLM 提炼',['prog'],'tool'],['finish','确认结论','按运行配置确认结论',[],'step']];\r
// 产物：每个环节交出去的东西。[id,产出它的环节,名称,存进 Context Source 的哪一格,之后谁用]\r
const PRODS=[['minutes','discuss','讨论纪要','contract','记录已确认的研究目标、约束和待澄清事项'],\r
 ['analysis','analyze','问题分析与方向','artifacts','填进提案的角色模板，每次提案都传'],\r
 ['cards','rtools','证据卡','literature','供后续调用检索，实际纳入的证据卡见调用清单'],\r
 ['proposals','propose','提案','artifacts','质询时必带'],['critiques','critique','质询意见','artifacts','修订时必带'],['revisions','revise','修订稿','artifacts','下一轮质询和评判时必带'],\r
 ['ranking','judge','预测与评审排序','artifacts','交给路线审批，选定的路线进入交接'],['pretestres','pretest','小测结果','artifacts','随方案一起交给审批'],\r
 ['handoff','approval','交接包','artifacts','选中路线的方案成为 Step 2 的编码任务'],\r
 ['diff','coder','代码改动','artifacts','交给检查门、预训练检查和评测'],['checkres','checks','检查结果','artifacts','不通过就回到编码修复'],\r
 ['pretrainres','pretrain','预训练检查报告','artifacts','不一致就回到编码修复'],['readings','evaluate','评测读数','memory','进决策的上下文；作为实验记录留在实验记忆'],\r
 ['decision','decide','决策记录','memory','跑完后变成记录卡，回到实验记忆'],['nextchange','change','下一项改动','artifacts','成为下一轮的编码任务'],\r
 ['insights','distill','经验','memory','以后的运行按阶段取用'],['report','finish','结论与报告','artifacts','运行结束时写出']];\r
const GATE_ID={analysis:'analysis',cards:'evidence',proposals:'proposal',ranking:'ranking',diff:'code',readings:'evaluation',decision:'reverify',report:'conclusion'},\r
 ACTOR={program:'程',model:'模',human:'人',director:'控'},ACTOR_NAME={program:'程序',model:'模型',human:'你',director:'主控'},RET_NODE={analysis:'analyze',proposal:'propose',code:'coder'},\r
 DECISION={pass:'通过',return:'退回',select:'选定',stop:'提前收尾'};\r
let GCFG=null, REWORK=[];\r
function gateRule(id){return FLOW?.gate_rules?.[GATE_ID[id]]}\r
function gateActors(id){\r
 const gate=GATE_ID[id];\r
 return RUN ? GCFG?.effective_gates?.[gate] : gateRule(id)?.default;\r
}\r
const gateRecs=id=>((T&&T.gates&&T.gates.records)||[]).filter(r=>r.gate===GATE_ID[id]);\r
const GCOL={程:'--tool',模:'--s1',人:'--m-human',控:'--a-lead'};\r
const AGENT_OF={analyze:'lead',refine:'lead',propose:'prop',revise:'prop',critique:'rev',coder:'coder',decide:'dec',change:'dec'};\r
const ALLSTEPS=S1.concat([RF]).concat(S2);\r
const LLMN=S1.concat(S2).filter(z=>(z[4]==='agent'||z[4]==='step'||z[0]==='pretest')&&z[0]!=='discuss').map(z=>z[0]);   // 走上下文拼接的环节\r
const feed=nk=>{const id=nk.slice(2),x=rgt(nk)-22,BY=262+DY,B2=582+D1;return S2.some(z=>z[0]===id)?\`M\${FXX} \${AB} V\${BY} H\${W-18} V\${B2} H\${x} V\${topY(nk)-3}\`:\`M\${FXX} \${AB} V\${BY} H\${LLMN.includes(id)?x:cx(nk)} V\${topY(nk)-3}\`};\r
const STACK=new Set(['propose','critique','revise','judge','coder','evaluate']);\r
let MODELS={strong:'strong',fast:'fast',coder:'coder'};\r
const ROLE_TXT=r=>r==='prog'?(LANG==='en'?'program, no model':'程序，不用模型'):r==='human'?(LANG==='en'?'Human':'人'):(MODELS[r]||r);\r
const POS={};\r
{let x=34,pz=null;CHIPS.forEach(([id,,,z])=>{if(pz&&z!==pz)x+=36;POS['c:'+id]={x,y:46,w:118,h:44};x+=152;pz=z})}\r
STAGES.forEach(([id],i)=>POS['p:'+id]={x:40,y:152+i*68,w:190,h:60});\r
const BX0=250,BX1=POS['c:kernel'].x-52;\r
const RQW=160;   // 分析和外部调研之间留给产物框“调研问题”的宽度\r
S1.forEach(([id],i)=>POS['n:'+id]={x:34+i*212+(i>2?RQW:0),y:334+D1,w:168,h:90});POS['n:refine']={x:34+5*212+RQW,y:444+D1,w:168,h:52};\r
POS['n:rq']={x:34+2*212+168+26,y:334+D1+19,w:130,h:52};\r
S2.forEach(([id],i)=>POS['n:'+id]={x:24+i*262,y:612+D2,w:180,h:90});\r
PRODS.forEach(([id,n])=>{const q=POS['n:'+n];POS['o:'+id]={x:q.x+q.w/2-56,y:q.y-PL+6,w:112,h:30}});\r
const GROUPS=[['g0','⓪ 讨论与启动 · Discuss & Start',['discuss','start'],'--m-human'],['g1','① 理解问题 · Analyze',['analyze'],'--s1'],['g2','② 外部调研 · Research',['research','rtools'],'--s1'],\r
 ['g3','③ 独立推理 · Propose',['propose','refine'],'--s1'],['g4','④ 辩论 · Debate',['critique','revise'],'--s1'],['g5','⑤ 评判、小测与路线审批 · Judge & Approval',['judge','pretest','approval'],'--s1'],\r
 ['g6','⑥ 实现与检查 · Implement',['coder','ctools','checks','pretrain'],'--s2'],['g7','⑦ 评测 · Evaluate',['evaluate'],'--s2'],['g8','⑧ 决策与演进 · Decide',['decide','change'],'--s2'],\r
 ['g9','⑨ 记忆整理与收尾 · Memory',['distill','finish'],'--s2']];\r
const GROUP_OF={};GROUPS.forEach(([g,,ids])=>ids.forEach(i=>GROUP_OF[i]=g));\r
const cx=k=>POS[k].x+POS[k].w/2,topY=k=>POS[k].y,bot=k=>POS[k].y+POS[k].h,lft=k=>POS[k].x,rgt=k=>POS[k].x+POS[k].w,cy=k=>POS[k].y+POS[k].h/2;\r
\r
let SVG,NODES={},EDGES={},CAP={},BADGE={},FRAMES={},BARS={},AVGCOMP={};\r
function txt(x,y,s,cls,anchor,p){const t=sv('text',{x,y,class:cls,'text-anchor':anchor||'start'},p||SVG);t.textContent=s;return t}\r
function draw(){const host=$('#stage');host.innerHTML='';SVG=sv('svg',{viewBox:\`0 -16 \${W} \${H+16}\`,role:'img'},host);\r
 sv('title',{},SVG).textContent='MARS 上下文加载与智能体循环';const LATE=[],cm0=css('--pipe');\r
 const m=sv('marker',{id:'ar',viewBox:'0 0 10 10',refX:'8',refY:'5',markerWidth:'6',markerHeight:'6',orient:'auto-start-reverse'},sv('defs',{},SVG));\r
 sv('path',{d:'M2 1L8 5L2 9',fill:'none',stroke:'context-stroke','stroke-width':'1.5','stroke-linecap':'round'},m);\r
 {LATE.push([W/2,AT+20,'Context Management',cm0,24,cm0]);LATE.push([W/2,11,'Context Source',cm0,24,cm0]);LATE.push([W/2,OT+20,'Agent Orchestration',css('--ins'),24,css('--ins')]);txt(40,AT+15,'点选一次模型调用可查看实际输入与上下文清单','lbl')}txt(34,300+DY,'Step 1 提案 · Propose','lbl');txt(24,578+D1,'Step 2 演进 · Evolve','lbl');\r
 const gf=sv('g',{},SVG);FRAMES={};\r
 {// 两个维度用底色分开：上面是 Memory（给 Agent 什么上下文），下面是 Orchestration（Agent 谁先谁后）\r
  const cm=css('--pipe'),co=css('--ins'),ttl=(x,y,t,c,sz)=>{const a=txt(x,y,t,'glbl','start',gf);a.setAttribute('fill',c);a.setAttribute('font-size',sz||'13');return a};\r
  sv('rect',{x:0,y:0,width:W,height:AB+8,rx:16,fill:cm,'fill-opacity':.07},gf);\r
  sv('rect',{x:0,y:OT,width:W,height:H-OT,rx:16,fill:co,'fill-opacity':.05},gf);\r
  sv('rect',{x:4,y:2,width:W-8,height:121,rx:14,fill:'none',stroke:cm,'stroke-opacity':.8,'stroke-dasharray':'6 5','stroke-width':1.2},gf);\r
  sv('rect',{x:4,y:OT+4,width:W-8,height:H-OT-8,rx:14,fill:'none',stroke:co,'stroke-opacity':.8,'stroke-dasharray':'6 5','stroke-width':1.2},gf);\r
}\r
 ZONES.forEach(([z,label,col])=>{const ks=CHIPS.filter(c=>c[3]===z).map(c=>'c:'+c[0]),x1=lft(ks[0])-12,x2=rgt(ks[ks.length-1])+12,c=css(col);\r
  sv('rect',{x:x1,y:22,width:x2-x1,height:90,rx:10,fill:c,'fill-opacity':.04,stroke:c,'stroke-opacity':.55,'stroke-width':1.2},gf);LATE.push([(x1+x2)/2,38,label,c,12,cm0])});\r
 GROUPS.forEach(([g,label,ids,col])=>{const ks=ids.map(i=>'n:'+i),x1=Math.min(...ks.map(lft))-10,x2=Math.max(...ks.map(rgt))+10,y1=Math.min(...ks.map(topY))-26-PL,\r
   y2=['g6','g7','g8','g9'].includes(g)?712+D2:512+D1;const c=css(col);\r
   const r=sv('rect',{x:x1,y:y1,width:x2-x1,height:y2-y1,rx:12,fill:c,'fill-opacity':0,stroke:c,'stroke-opacity':.35,'stroke-dasharray':'5 4','stroke-width':1},gf);\r
   const t=txt(x1+10,y1+15,label,'glbl','start',gf);t.setAttribute('fill',c);FRAMES[g]={r,t,base:label,col:c}});\r
 const ge=sv('g',{},SVG);\r
 CHIPS.forEach(([id,,t])=>{const s='c:'+id,two=t==='E'&&SECOND[id]!=null,dn=(dx,dash)=>sv('path',{d:\`M\${cx(s)+dx} \${bot(s)+(id==='memlib'?17:1)} V\${AT-3}\`,class:'edge','marker-end':'url(#ar)',...(dash?{'stroke-dasharray':'4 4'}:{})},ge);\r
  if(t==='S'){const k=CHIPS.filter(c=>c[2]==='S').findIndex(c=>c[0]===id);EDGES[s]=sv('path',{d:\`M\${cx(s)} \${bot(s)+1} V\${380+k*4} H\${BX1+8}\`,class:'edge','marker-end':'url(#ar)'},ge)}\r
  else{EDGES[s]=dn(two?-12:0,t==='R');if(two)EDGES['c2:'+id]=dn(12,true)}});\r
 const seq=(list,pre,col)=>{for(let i=0;i<list.length-1;i++){const a=pre+list[i][0],b=pre+list[i+1][0],both=['research>rtools','coder>ctools'].includes(list[i][0]+'>'+list[i+1][0]);\r
  const key=list[i][0]+'>'+list[i+1][0];if(key==='change>distill')continue;const vary=['discuss>start','analyze>research','research>rtools','rtools>propose','coder>ctools','decide>change','judge>pretest','pretest>approval','checks>pretrain','pretrain>evaluate'].includes(key);\r
  EDGES['s:'+key]=sv('line',{x1:rgt(a)+(both?4:2),y1:cy(a),x2:lft(b)-4,y2:cy(b),stroke:css(col),'stroke-width':1.3,'marker-end':'url(#ar)',...(both?{'marker-start':'url(#ar)'}:{}),...(vary?{'stroke-dasharray':'5 4'}:{}),opacity:.8},ge)}};\r
 for(let i=0;i<STAGES.length-1;i++){const a='p:'+STAGES[i][0],b='p:'+STAGES[i+1][0];EDGES['s:'+STAGES[i][0]+'>'+STAGES[i+1][0]]=sv('line',{x1:cx(a),y1:bot(a),x2:cx(b),y2:topY(b)-2,stroke:css('--pipe'),'stroke-width':1.3,'marker-end':'url(#ar)',opacity:.8},ge)}\r
 seq(S1,'n:','--s1');\r
 {const e=EDGES['s:analyze>research'];e.setAttribute('x1',rgt('n:rq')+2);EDGES.rqin=sv('line',{x1:rgt('n:analyze')+2,y1:cy('n:analyze'),x2:lft('n:rq')-4,y2:cy('n:rq'),stroke:css('--s1'),'stroke-width':1.3,'marker-end':'url(#ar)',opacity:.8},ge)}seq(S2,'n:','--s2');\r
 // 上下文拼接单独成框；拼好的提示词从框里出来，沿总线进入每个调用模型的环节\r
 {const c=css('--pipe'),BY=262+DY,B2=582+D1,TX=W-18,FX=FXX;\r
  sv('rect',{x:28,y:AT,width:W-56,height:AB-AT,rx:10,fill:c,'fill-opacity':.04,stroke:c,'stroke-opacity':.7,'stroke-width':1.3},gf);\r
  const s1=LLMN.filter(id=>S1.some(z=>z[0]===id)),s2=LLMN.filter(id=>S2.some(z=>z[0]===id)),dx=id=>rgt('n:'+id)-22;\r
  sv('path',{d:\`M\${FX} \${AB} V\${BY} M\${dx(s1[0])} \${BY} H\${TX} V\${B2} H\${dx(s2[0])}\`,stroke:c,'stroke-width':1.3,'stroke-opacity':.7,fill:'none'},ge);\r
  s1.forEach(id=>sv('path',{d:\`M\${dx(id)} \${BY} V\${topY('n:'+id)-3}\`,stroke:c,'stroke-width':1.3,'stroke-opacity':.7,fill:'none','marker-end':'url(#ar)'},ge));\r
  s2.forEach(id=>sv('path',{d:\`M\${dx(id)} \${B2} V\${topY('n:'+id)-3}\`,stroke:c,'stroke-width':1.3,'stroke-opacity':.7,fill:'none','marker-end':'url(#ar)'},ge));\r
  txt(FX+10,BY-3,'上下文 → 各 Agent','lbl')}\r
 const arc=(a,b,depth,label,col,dx=0,ex=0)=>{const x1=cx(a)+dx,x2=cx(b)+ex,y=bot(a);sv('path',{d:\`M\${x1} \${y} C\${x1} \${y+depth} \${x2} \${y+depth} \${x2} \${y+4}\`,class:'loop',stroke:css(col),'stroke-dasharray':'5 4','marker-end':'url(#ar)'},ge);txt((x1+x2)/2,y+depth*.75+14,label,'lbl','middle')};\r
 arc('n:revise','n:critique',34,'按预算与质询结果迭代','--s1');\r
 arc('n:checks','n:coder',34,'检查失败 → 修复','--s2',0,-45);arc('n:decide','n:coder',72,'继续 → 下一项改动','--s2',-30,0);arc('n:change','n:coder',112,'补出的下一项改动','--s2',0,45);\r
 {const x1=cx('n:decide')+35,x2=cx('n:distill'),y=bot('n:decide');sv('path',{d:\`M\${x1} \${y} C\${x1} \${y+40} \${x2} \${y+40} \${x2} \${y+4}\`,class:'loop',stroke:css('--s2'),'stroke-dasharray':'5 4','marker-end':'url(#ar)'},ge);txt((x1+x2)/2+40,y+46,'停止 → 收尾','lbl','middle')}\r
 EDGES.handoff=sv('path',{d:\`M\${cx('n:approval')} \${bot('n:approval')} V\${560+D1} H\${lft('n:coder')+16} V\${topY('n:coder')-4}\`,class:'loop',stroke:css('--s1'),'marker-end':'url(#ar)'},ge);\r
 EDGES.bypass=sv('path',{d:\`M\${cx('n:analyze')} \${bot('n:analyze')} V\${506+D1} H\${lft('n:propose')-8} V\${cy('n:propose')+10} H\${lft('n:propose')-3}\`,class:'loop',stroke:css('--s1'),'marker-end':'url(#ar)'},ge);\r
 txt(cx('n:analyze')+10,501+D1,'问题分析与方向 → Proposer（按调用记录）','lbl');\r
 sv('path',{d:\`M\${cx('n:start')} \${bot('n:start')} V\${534+D1} H\${cx('n:refine')} V\${bot('n:refine')+3}\`,class:'loop',stroke:css('--mut'),'stroke-dasharray':'5 4','marker-end':'url(#ar)'},ge);\r
 txt(cx('n:start')+10,529+D1,'你给了方案：跳过分析，直接细化','lbl');\r
 sv('path',{d:\`M\${rgt('n:refine')} \${cy('n:refine')} H\${cx('n:approval')+30} V\${bot('n:approval')+3}\`,class:'loop',stroke:css('--mut'),'stroke-dasharray':'5 4','marker-end':'url(#ar)'},ge);\r
 txt(cx('n:judge'),cy('n:refine')+16,'细化后直接送审批','lbl','middle');\r
 txt(cx('n:approval')-10,554+D1,'交接包：选中的路线进入 Step 2','lbl','end');\r
 sv('path',{d:\`M\${cx('n:decide')+40} \${bot('n:decide')} V\${858+D2} H14 V\${548+D1} H\${cx('n:analyze')-40} V\${bot('n:analyze')+4}\`,class:'loop',stroke:css('--mut'),'stroke-dasharray':'5 4','marker-end':'url(#ar)'},ge);\r
 txt(900,852+D2,'前沿停滞或路线全被否定 → 回到 Step 1 重新分析','lbl','middle');\r
 sv('path',{d:\`M\${rgt('n:finish')} \${cy('n:finish')} H\${W-6} V12 H\${cx('c:literature')}\`,class:'fb'},ge);\r
 sv('path',{d:\`M40 \${276+DY} H\${W-6}\`,class:'fb'},ge);\r
 ['literature','artifacts','memory'].forEach(c=>sv('path',{d:\`M\${cx('c:'+c)} 12 V\${topY('c:'+c)-4}\`,class:'fb','marker-end':'url(#ar)'},ge));\r
 {const C2=570+D1;sv('path',{d:\`M40 \${C2} H\${W-6}\`,class:'fb'},ge);\r
  PRODS.forEach(([id,n,,dest])=>{const o='o:'+id,c=css(CHIPCOL[dest]),up=S2.some(z=>z[0]===n)?C2:276+DY;\r
   sv('path',{d:\`M\${cx(o)} \${topY('n:'+n)} V\${bot(o)+3}\`,fill:'none',stroke:c,'stroke-width':1.2,'stroke-dasharray':'2 3','marker-end':'url(#ar)'},ge);\r
   EDGES[o]=sv('path',{d:\`M\${cx(o)} \${topY(o)} V\${up}\`,class:'fb'},ge)});EDGES.cards=EDGES['o:cards']}\r
 txt(W-12,294+DY,'产物写回来源：各步产物、实验记忆、外部文献','lbl','end');\r
 EDGES.human=sv('path',{d:\`M\${lft('n:start')+20} \${topY('n:start')} V\${288+DY} H20 V119 H\${lft('c:contract')+14} V\${bot('c:contract')+5}\`,class:'loop',stroke:css('--m-human'),'stroke-width':1.6,'marker-end':'url(#ar)'},ge);\r
 EDGES.humanNote=sv('path',{d:\`M\${lft('n:approval')+20} \${topY('n:approval')} V\${281+DY} H12 V19 H\${cx('c:notes')} V\${topY('c:notes')-4}\`,class:'loop',stroke:css('--m-human'),'stroke-width':1.6,'marker-end':'url(#ar)'},ge);\r
 EDGES.dyn=sv('path',{d:'',class:'edge on'},ge);EDGES.dyn.style.display='none';\r
 CHIPS.forEach(([id,t],i)=>box('c:'+id,t,null,CHIPCOL[id]||'--k-role','src',id));\r
 STAGES.forEach(([id,t,s])=>box('p:'+id,t,s,'--pipe','stage',id));\r
 S1.concat([RF]).concat(S2).forEach(([id])=>{if(!STACK.has(id))return;const p=POS['n:'+id],c=css(S2.some(z=>z[0]===id)?'--s2':'--s1');\r
  [8,4].forEach(o=>sv('rect',{x:p.x+o,y:p.y-o,width:p.w,height:p.h,rx:9,fill:css('--panel'),stroke:c,'stroke-opacity':.35,'stroke-width':1},SVG))});\r
 S1.forEach(([id,t,a,r,ty])=>box('n:'+id,t,'',ty==='human'?'--m-human':ty==='tool'?'--tool':'--s1','step',id,a,r));\r
 {const p=POS['n:rq'];sv('rect',{x:p.x,y:p.y,width:p.w,height:p.h,rx:4,fill:css('--panel')},SVG)}\r
 PRODS.forEach(([id,n,t,dest])=>{const k='o:'+id,p=POS[k];sv('rect',{x:p.x,y:p.y,width:p.w,height:p.h,rx:4,fill:css('--panel')},SVG);box(k,t,null,CHIPCOL[dest],'prod',id);\r
  NODES[k].r.setAttribute('rx',4);NODES[k].r.setAttribute('stroke-dasharray','2 2');NODES[k].g.querySelector('text.ttl').style.fontSize='11.5px'});\r
 box('n:rq','调研问题','','--k-msg','mini','rq','分析的产物 · 含检索词',[]);NODES['n:rq'].r.setAttribute('rx',4);NODES['n:rq'].r.setAttribute('stroke-dasharray','2 2');\r
 box('n:refine',RF[1],'','--s1','mini','refine',RF[2],RF[3]);NODES['n:refine'].r.setAttribute('stroke-dasharray','4 3');\r
 S2.forEach(([id,t,a,r,ty])=>box('n:'+id,t,'',ty==='human'?'--m-human':ty==='tool'?'--tool':'--s2','step',id,a,r));\r
 ALLSTEPS.forEach(([id,,,,ty])=>{if(ty==='step'&&NODES['n:'+id]){NODES['n:'+id].r.setAttribute('fill-opacity',.03)}});\r
 sv('line',{x1:cx('n:propose'),y1:bot('n:propose')+2,x2:cx('n:refine'),y2:topY('n:refine')-2,stroke:css('--mut'),'stroke-dasharray':'3 3'},SVG);\r
 const tag=(id,x,y,w,label,dash)=>{const g=sv('g',{class:'nd'},SVG),c=css('--tool');sv('rect',{x,y,width:w,height:26,rx:8,fill:c,'fill-opacity':.06,stroke:c,'stroke-opacity':.6,'stroke-width':1,...(dash?{'stroke-dasharray':'5 4'}:{})},g);\r
  txt(x+w/2,y+17,label,'sub','middle',g);g.onclick=()=>{stopPlay();info('step',id,'x:'+id)}};\r
 tag('orchestrator',612,283+DY,290,'Orchestrator · 程序 · 按状态机推进各阶段');\r
 {// 主控 Director 的位置：编排区顶上一条横栏。实色块=研究前讨论；虚线部分=运行中的职责\r
  const c=css('--a-lead'),y=OT+36,h=30,x0=30,bw=230,g=sv('g',{class:'nd'},SVG);\r
  sv('rect',{x:x0+bw,y,width:W-60-bw,height:h,rx:8,fill:c,'fill-opacity':.05,stroke:c,'stroke-opacity':.7,'stroke-dasharray':'5 4','stroke-width':1.2},g);\r
  sv('rect',{x:x0,y,width:bw,height:h,rx:8,fill:c,'fill-opacity':.92},g);\r
  const a=txt(x0+bw/2,y+20,'主控 Director Agent','ttl','middle',g);a.style.fill='#fff';const tg=txt(x0+8,y+11,'AGENT','pill','start',g);tg.style.fill='#fff';tg.style.fontSize='8.5px';tg.style.fontWeight='700';tg.style.letterSpacing='1px';\r
  txt(x0+bw+14,y+19,'研究前：和你讨论，起草目标与纪要。　运行中：在带「控」标记的把关点检查产物，AI 接管时代替你做决定并写下理由','lbl','start',g).setAttribute('fill',css('--fg'));\r
  sv('path',{d:\`M\${lft('n:discuss')+14} \${y+h} V\${topY('n:discuss')-4}\`,fill:'none',stroke:c,'stroke-width':1.6,'marker-end':'url(#ar)'},g);g.onclick=()=>{stopPlay();info('step','director','x:director')};\r
  PRODS.forEach(([id])=>{const rule=gateRule(id),enabled=gateActors(id);if(!rule||!enabled)return;const o='o:'+id,yy=bot(o)+2,pill=(x,t,on)=>{const cc=css(GCOL[ACTOR[t]]),pg=sv('g',{},SVG);sv('rect',{x,y:yy,width:15,height:12,rx:3,fill:cc,'fill-opacity':on?.92:0,stroke:cc,'stroke-width':1,...(on?{}:{'stroke-dasharray':'2 2'})},pg);\r
     const tt=txt(x+7.5,yy+9.5,LANG==='en'?({program:'P',model:'M',human:'H',director:'D'}[t]||t):ACTOR[t],'pill','middle',pg);tt.style.fontSize='9px';tt.style.fontWeight='700';tt.style.fill=on?'#fff':cc;sv('title',{},pg).textContent=ACTOR_NAME[t]+(on?(RUN?' · 已启用':' · 内核默认'):' · 可选')};\r
    const on=enabled,off=RUN?[]:rule.optional.filter(a=>!on.includes(a));on.forEach((t,i)=>pill(cx(o)-6-(on.length-i)*17+2,t,true));off.forEach((t,i)=>pill(cx(o)+6+i*17,t,false))})}\r
 {const c=css('--bad'),seen={},g=sv('g',{},SVG);\r
  REWORK.forEach(([pid,t],i)=>{const o='o:'+pid,n='n:'+PRODS.find(z=>z[0]===pid)[1],tk='n:'+t,k=seen[t]=(seen[t]||0)+1,tx=cx(tk)-68-k*6,yT=topY(tk)-3,x0=lft(o),y0=cy(o);\r
   const sameRow=Math.abs(topY(n)-topY(tk))<5,yc=topY(n)-PL+2-k*3;\r
   const d=n===tk?\`M\${x0} \${y0} H\${tx} V\${yT}\`:sameRow?\`M\${x0} \${y0} H\${x0-10} V\${yc} H\${tx} V\${yT}\`:\`M\${x0} \${y0} H\${x0-10} V\${yc} H8 V\${topY(tk)-PL-1} H\${tx} V\${yT}\`;\r
   EDGES['rw:'+i]=sv('path',{d,fill:'none',stroke:c,'stroke-width':1.5,'stroke-dasharray':'6 4','marker-end':'url(#ar)',opacity:.85},g);sv('title',{},EDGES['rw:'+i]).textContent=NODE_NAME[PRODS.find(z=>z[0]===pid)[1]]+' → '+NODE_NAME[t]})}\r
 {const gt=sv('g',{},SVG);LATE.forEach(([x,y,t,c,sz,tint])=>{const w=[...t].reduce((a,ch)=>a+(ch.charCodeAt(0)>255?sz:sz*.6),0)+16;\r
   sv('rect',{x:x-w/2,y:y-sz,width:w,height:sz+5,rx:4,fill:css('--panel')},gt);sv('rect',{x:x-w/2,y:y-sz,width:w,height:sz+5,rx:4,fill:tint,'fill-opacity':.07},gt);\r
   const a=txt(x,y,t,'glbl','middle',gt);a.setAttribute('fill',c);a.style.fontSize=sz+'px'})}\r
 sv('g',{id:'fx'},SVG);asmEmpty()}\r
const PILLS={};\r
// 文字放不下时先缩小英文，再整体压窄\r
function fitText(t,max,small){try{if(!t.getComputedTextLength())return;for(const sz of [9.5,8.5]){if(t.getComputedTextLength()<=max||!small)break;small.style.fontSize=sz+'px'}\r
 if(t.getComputedTextLength()>max){t.setAttribute('textLength',max);t.setAttribute('lengthAdjust','spacingAndGlyphs')}}catch(e){}}\r
function box(k,title,sub,col,kind,id,agent,roles){const p=POS[k],c=css(col),gg=sv('g',{class:kind==='src'?'chip':kind==='stage'?'stg':'nd'},SVG);\r
 const r=sv('rect',{x:p.x,y:p.y,width:p.w,height:p.h,rx:9,fill:c,'fill-opacity':.07,stroke:c,'stroke-opacity':.45,'stroke-width':1},gg);\r
 const ty=kind==='stage'?p.y+19:kind==='step'?p.y+21:kind==='mini'?p.y+20:p.y+p.h/2+5;\r
 // Agent 一眼可辨：实色标题栏 + 白字 + 角标；模型步骤、程序、人没有标题栏\r
 const isAgent=(kind==='step'||kind==='mini')&&(ALLSTEPS.find(z=>z[0]===id)||[])[4]==='agent';\r
 if(isAgent){const x=p.x,y=p.y,w=p.w,hh=29;sv('path',{d:\`M\${x} \${y+hh} V\${y+9} Q\${x} \${y} \${x+9} \${y} H\${x+w-9} Q\${x+w} \${y} \${x+w} \${y+9} V\${y+hh} Z\`,fill:c,'fill-opacity':.92},gg);\r
  const tg=txt(x+8,y+12,'AGENT','pill','start',gg);tg.style.fill='#fff';tg.style.fontSize='8.5px';tg.style.fontWeight='700';tg.style.letterSpacing='1px';tg.setAttribute('opacity',.85)}\r
 {const en=EN[k],eng=LANG==='en'&&en;const tt=txt(p.x+p.w/2,ty,eng?(kind==='stage'?title.slice(0,2)+en:en):title,'ttl','middle',gg);if(isAgent)tt.style.fill='#fff';\r
  if(eng){if(isAgent)tt.setAttribute('y',p.y+23);fitText(tt,p.w-12)}\r
  else if(en&&(kind==='src'||kind==='prod')){tt.setAttribute('y',p.y+(kind==='src'?19:13));const e=txt(p.x+p.w/2,p.y+(kind==='src'?34:25),en,'en','middle',gg);e.style.fontSize=kind==='src'?'10px':'8.5px';fitText(e,p.w-8)}\r
  else if(en&&isAgent){tt.setAttribute('y',p.y+23);const e=txt(p.x+p.w-8,p.y+12,en,'en','end',gg);e.style.fill='#fff';e.style.fontSize='9.5px';e.style.fontWeight='600';e.setAttribute('opacity',.9);fitText(e,p.w-52)}\r
  else if(en){const s=sv('tspan',{dx:5,class:'en'},tt);s.textContent=en;s.style.fontSize='10.5px';fitText(tt,p.w-(isAgent?10:12),s)}}\r
 let cap=null;if(kind==='mini'){txt(p.x+p.w/2,p.y+38,agent,'sub','middle',gg);cap=[txt(-99,-99,'','sub','middle',gg)]}\r
 else if(kind==='stage'){cap=[txt(p.x+p.w/2,p.y+36,sub,'sub','middle',gg),txt(p.x+p.w/2,p.y+51,'','sub','middle',gg)]}\r
 else if(kind==='step'){const at=txt(p.x+p.w/2,p.y+39,agent,'agent','middle',gg);if(AGENT_OF[id]){at.setAttribute('fill',css('--a-'+AGENT_OF[id]));at.setAttribute('font-weight','700')}\r
  const labs=roles.map(ro=>ROLE_TXT(ro)),ws=labs.map(l=>Math.min(p.w-10,[...l].reduce((w,ch)=>w+(ch.charCodeAt(0)>255?10.8:6.3),0)+14)),gap=6,tot=ws.reduce((a,b)=>a+b,0)+gap*(ws.length-1);let x0=p.x+(p.w-tot)/2;PILLS[k]=[];\r
  roles.forEach((ro,ix)=>{const mc=css('--m-'+ro);const pg=sv('g',{},gg);const pr=sv('rect',{x:x0,y:p.y+48,width:ws[ix],height:16,rx:8,fill:mc,'fill-opacity':.14,stroke:mc,'stroke-opacity':.7,'stroke-width':.8},pg);\r
   const pt=txt(x0+ws[ix]/2,p.y+60,labs[ix],'pill','middle',pg);pt.setAttribute('fill',mc);PILLS[k].push({role:ro,rect:pr});x0+=ws[ix]+gap});\r
  cap=[txt(p.x+p.w/2,p.y+74,'','sub','middle',gg)];BARS[k]=sv('g',{},gg)}\r
 const b=sv('text',{x:p.x+p.w-7,y:p.y+13,'text-anchor':'end',class:'badge',fill:c},gg);\r
 NODES[k]={g:gg,r,col:c};CAP[k]=cap;BADGE[k]=b;gg.onclick=()=>{stopPlay();info(kind==='mini'?'step':kind,id,k)}}\r
function pillOn(k,role){(PILLS[k]||[]).forEach(p=>{const on=p.role===role;p.rect.setAttribute('fill-opacity',on?.45:.14);p.rect.setAttribute('stroke-width',on?1.6:.8)})}\r
function light(k,on,strong){const n=NODES[k];if(!n)return;n.r.setAttribute('fill-opacity',on?(strong?.2:.14):.07);n.r.setAttribute('stroke-opacity',on?.95:.45);n.r.setAttribute('stroke-width',on?(strong?2:1.5):1)}\r
function frameOn(g,extra){for(const k in FRAMES){const F=FRAMES[k],on=k===g;F.r.setAttribute('fill-opacity',on?.06:0);F.r.setAttribute('stroke-opacity',on?.95:.35);\r
  F.r.setAttribute('stroke-dasharray',on?'none':'5 4');F.r.setAttribute('stroke-width',on?1.6:1);\r
  let t=F.base;if(on){const w=+F.r.getAttribute('width')-20,est=str=>[...str].reduce((a,ch)=>a+(ch.charCodeAt(0)>255?12:6.6),0);\r
   t='▶ '+F.base;if(extra&&est(t+' · '+extra)<w)t+=' · '+extra;else if(est(t)>w)t='▶ '+F.base.replace(/\\s*·.*$/,'')+(extra&&est(F.base.replace(/\\s*·.*$/,'')+extra)+40<w?' · '+extra:'')}\r
  F.t.textContent=t}}\r
function resetFx(){pipeClear();frameOn(null);for(const k in NODES){light(k,false);BADGE[k].textContent='';pillOn(k,null)}for(const k in BARS)setBar(k,AVGCOMP[k.slice(2)]);for(const k in EDGES)if(k!=='dyn')EDGES[k].classList.remove('on');\r
 EDGES.dyn.style.display='none';$('#fx').innerHTML='';STAGES.forEach(([id,,s])=>{CAP['p:'+id][0].textContent=s;CAP['p:'+id][1].textContent=id==='rank'&&SUMN?\`本次运行模型写摘要 \${SUMN} 次\`:''});\r
 for(const [id] of ALLSTEPS)CAP['n:'+id][0].textContent=STAT[id]||''}\r
function particle(path,col,delay,dur){const c=sv('circle',{r:3.2,fill:col,opacity:0},$('#fx'));const L=path.getTotalLength();const t0=performance.now()+delay;\r
 return new Promise(res=>{const f=t=>{const u=(t-t0)/dur;if(u<0)return requestAnimationFrame(f);if(u>=1){c.remove();return res()}\r
  const pt=path.getPointAtLength(L*u);c.setAttribute('cx',pt.x);c.setAttribute('cy',pt.y);c.setAttribute('opacity',1);requestAnimationFrame(f)};requestAnimationFrame(f)})}\r
function pulse(k){const p=POS[k];sv('rect',{x:p.x,y:p.y,width:p.w,height:p.h,rx:9,fill:'none',stroke:NODES[k].col,class:'pulse'},$('#fx'))}\r
\r
const NODE_NAME=Object.fromEntries(ALLSTEPS.concat(CHIPS.map(c=>[c[0],c[1]])));NODE_NAME.director='主控 Director Agent';NODE_NAME.tools='工具与任务说明';NODE_NAME.ctxsum='写摘要';\r
const ASM_RANK=['必带的固定在前；其余按 相关度 × 强度 × 新近度 从高到低排。相关度 = BM25 关键词匹配（英文词 + 中文二字组），不用向量、不调模型','放不下时缩短：全文 → 摘要 → 一行索引 → 丢弃。背景资料和大段证据的摘要由快模型写，写过的存下来重复用；记忆库卡、证据卡、技能说明本来就是卡片，直接用'];\r
function asmEmpty(){if(!SVG||document.getElementById('asmg'))return;const g=sv('g',{id:'asmg'},SVG),X0=BX0,X1=BX1,c=css('--mut');\r
 [[164,170,'草稿 · 收集到的候选'],[370,376,'成稿 · 这次调用的上下文']].forEach(([ly,by,t])=>{const a=txt(X0,ly,t,'ttl','start',g);a.setAttribute('font-size','12');a.setAttribute('fill',c);\r
  sv('rect',{x:X0,y:by,width:X1-X0,height:16,rx:3,fill:c,'fill-opacity':.08,stroke:c,'stroke-opacity':.5,'stroke-dasharray':'4 4'},g);txt((X0+X1)/2,by+12,'空 · 还没选调用','lbl','middle',g)});\r
 const ml=(y,t)=>txt(X0,y,t,'lbl','start',g).setAttribute('fill',css('--fg'));\r
 ml(244,'预算按模型配置计算。先留出角色模板和产物格式要占的长度，剩下的给草稿里的条目');\r
 sv('rect',{x:X0,y:252,width:520,height:12,rx:2,fill:c,'fill-opacity':.08,stroke:c,'stroke-opacity':.5,'stroke-dasharray':'4 4'},g);txt(X0+536,262,'预留 · 条目用掉 · 剩余（选一次调用后显示）','lbl','start',g);\r
 ml(312,ASM_RANK[0]);ml(328,ASM_RANK[1])}\r
`;function g({t:r}){const[e,n]=a.useState(100),{lang:s,theme:o}=c(),i='<!doctype html><meta charset="utf-8">'+l.replace("(prefers-color-scheme:dark)",o==="dark"?"all":"not all")+`body{margin:0;padding:0}#stage{width:100%;overflow:visible}#stage svg{display:block;width:100%;height:auto;min-width:0;pointer-events:none}</style><div id="stage"></div><script>const FLOW=null,RUN='',T=null,LANG="`+s+'";'+p+`
draw();<\/script>`;return t.jsxs("section",{className:"panel panorama",children:[t.jsxs("div",{className:"wb-row",children:[t.jsx("button",{className:"btn","aria-label":r("缩小","Zoom out"),disabled:e===100,onClick:()=>n(e-50),children:"−"}),t.jsxs("button",{className:"btn",title:r("适应窗口","Fit to window"),onClick:()=>n(100),children:[e,"%"]}),t.jsx("button",{className:"btn","aria-label":r("放大","Zoom in"),disabled:e>=500,onClick:()=>n(e+50),children:"+"})]}),t.jsx("div",{children:t.jsx("iframe",{sandbox:"allow-scripts",title:r("原版全景架构图","Original architecture"),style:{width:e+"%"},srcDoc:i})})]})}export{g as default};
