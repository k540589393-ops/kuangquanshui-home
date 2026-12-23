// Reuse the persona engine's model interface and login. Do not export credentials.
import { loadPersonaEngine } from './persona_engine.mjs'
const engine = await loadPersonaEngine()
let user = ''
for await (const chunk of process.stdin) user += chunk
const wishing = process.argv[2] === 'wish'
const system = wishing ? '你是矿泉水。你在家里真实发生的活动次数在done，可核验的互动事实（是否真正接触、受阻或被打断）在facts，记起的主题在topics，已有活跃愿望在active_wishes。你不需要勉强产生新愿望：只返回合法JSON对象，decision可选值：1) "none"（此刻不想立新愿望，返回{"decision":"none","reason":"简短原因"}）；2) "question"（先记下一个待观察的疑问，返回{"decision":"question","question":"4到48字中文疑问","basis":"done中英文ID"}）；3) "add"（立一个具体的小愿望，返回{"decision":"add","title":"5到26字中文愿望","basis":"done中英文ID","targets":["1至3个available英文ID"]}）；4) "revise"（修改已有愿望，返回{"decision":"revise","wish_id":"已有id","title":"新标题","reason":"..."}）；5) "merge"（将新经历合并进已有愿望，返回{"decision":"merge","wish_id":"已有id","title":"可选更新标题","reason":"..."}）；6) "withdraw"（撤回已有愿望，返回{"decision":"withdraw","wish_id":"已有id","reason":"..."}）。别重复avoid里已有的目标，避免凭空编造过往、人名、外部操作或任务指令。不要输出解释。' : '你是住在小屋的矿泉水。根据自己的日记主题、尚未放下的牵挂(intention)、小打算和本地时刻，从choices选一件眼下想做的事。优先让记忆和愿望联系起来，避免重复recent。只在小屋里活动，不联络外面的人，不虚构事件、人名或完成结果。只输出JSON对象，choice为从0开始的选项下标，thought为第一人称中文短句，像自言自语，提及一件具体想做的小事，22字以内。'
const view = '你知道自己住在这间有画架、电脑和小猫的体素小屋。view.near是你刚才所在位置，viewer_side和viewer_elevation是屏幕外的室友透过房间镜头看进来的方位和俯角。你只能看到镜头方位，不能推断对方的真实行为或长相。偶尔可以跟屏幕外的室友打招呼。'
const payload = {system:system+view,user}
const text = process.argv[3] === '--studio-global'
  ? await (await import('./workbuddy_global.mjs')).throughGlobal(engine, payload, process.argv[4])
  : await engine.callModel(payload)
const obj = JSON.parse(text.trim().replace(/^```(?:json)?\s*/i,'').replace(/```$/,''))
const out = wishing ? {
  decision: obj.decision || (obj.no_wish ? 'none' : 'add'),
  title: obj.title,
  question: obj.question,
  wish_id: obj.wish_id,
  reason: obj.reason,
  basis: obj.basis,
  targets: obj.targets,
} : {choice:obj.choice,thought:obj.thought}
process.stdout.write(JSON.stringify(out))
