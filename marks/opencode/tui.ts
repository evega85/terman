// Status mark in the tab name for OpenCode 2, the same marks as agent-mark.sh gives Claude Code and agy:
//   ⏳ working   🔴 needs you or failed   🔵 its turn is over, a helper still runs   ✅ done
// OpenCode works in one background service for all tabs, so this runs in the part that draws the tab and looks only
// at the chat on screen there. Linked into ~/.config/opencode/plugins by agent-mark-setup.py.
import { spawn } from "node:child_process"
import { realpathSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"

const script = join(dirname(realpathSync(fileURLToPath(import.meta.url))), "..", "agent-mark.sh")
const events = /^(session\.execution\.|permission\.|form\.)/

export default {
  id: "terman.marks",
  setup(context: any) {
    const { renderer, data, ui } = context
    const ended = new Map<string, string>() // chat -> mark of its last turn
    const since = new Map<string, number>() // chat -> when that turn started
    const quiet = new Set<string>() // stopped with Esc: you did that yourself, so no sound
    const shown = new Map<string, string>()
    let title = "OpenCode"
    let timer: ReturnType<typeof setTimeout> | undefined

    const chat = () => {
      const route = ui.router.current()
      return route.type === "session" ? (data.session.root(route.sessionID) ?? route.sessionID) : undefined
    }
    const mark = (root: string) => {
      const family: string[] = data.session.family(root) ?? [root]
      const asks = (id: string) =>
        data.session.permission.list(id)?.length || data.session.form.list(id, data.session.get(id)?.location)?.length
      if (family.some(asks)) return "🔴"
      if (data.session.status(root) === "running") return "⏳"
      if (family.some((id) => id !== root && data.session.status(id) === "running")) return "🔵"
      return ended.get(root) ?? ""
    }
    const current = () => {
      try {
        const root = chat()
        return root ? { root, now: mark(root) } : undefined
      } catch {
        return undefined // a broken mark must never stop OpenCode
      }
    }

    const write = renderer.setTerminalTitle
    const put = (now: string) => write.call(renderer, now && title ? `${now} ${title}` : title)
    // OpenCode sets the title itself (chat name, other chat, empty on exit): keep it and add the mark
    const ours = (text: string) => {
      title = text
      put(current()?.now ?? "")
    }
    renderer.setTerminalTitle = ours

    const update = () => {
      timer = undefined
      if (renderer.isDestroyed) return
      const state = current()
      if (!state) return
      const { root, now } = state
      if (shown.get(root) === now) return
      shown.set(root, now)
      put(now)
      if ((now === "✅" || now === "🔴") && since.has(root) && !quiet.has(root))
        spawn(script, ["opencode", now, String(since.get(root))], { stdio: "ignore" }).on("error", () => {})
    }

    const stop = data.listen(({ details }: any) => {
      if (!events.test(details.type)) return
      const id = details.data?.sessionID
      if (id && details.type === "session.execution.started") {
        ended.delete(id)
        quiet.delete(id)
        since.set(id, Math.floor(Date.now() / 1000))
      } else if (id && details.type === "session.execution.succeeded") ended.set(id, "✅")
      else if (id && details.type === "session.execution.failed") ended.set(id, "🔴")
      else if (id && details.type === "session.execution.interrupted") {
        ended.set(id, "✅")
        quiet.add(id)
      }
      timer ??= setTimeout(update, 50) // after OpenCode's own lists have the change
    })

    return () => {
      stop()
      clearTimeout(timer)
      if (renderer.setTerminalTitle === ours) renderer.setTerminalTitle = write
      if (!renderer.isDestroyed) write.call(renderer, title)
    }
  },
}
