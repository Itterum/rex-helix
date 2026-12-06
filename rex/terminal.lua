-- A dedicated terminal shortcut; native Split Pane can repeat hx or yazi.
rex.action{
  name = "rex_helix_terminal_below",
  title = "Rex Helix: Terminal Below",
  category = "Rex Helix",
  run = function(ctx)
    if not ctx.block_id then error("Select a terminal pane first") end
    local process, err = rex.block.call("com.superlogical.terminal", "process", {})
    if not process then error(err) end
    local foreground = process.foreground or {}
    local child = process.child or {}
    local result, split_err = rex.session.new_split{
      anchor_id = ctx.block_id,
      direction = "vertical",
      side = "after",
      ratio = 0.7,
      focus = true,
      layout = rex.layout.block{
        flavor = "com.superlogical.terminal.shell",
        options = {
          shell = "none",
          command = { "pwsh.exe" },
          cwd = foreground.cwd or child.cwd,
        },
      },
    }
    if not result then error(split_err) end
    return result
  end,
}

rex.bind("ctrl+shift+j", "rex_helix_terminal_below")
