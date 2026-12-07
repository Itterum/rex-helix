-- A dedicated terminal shortcut; native Split Pane can repeat hx or yazi.
local function open_below(ctx, tool, ratio)
    if not ctx.block_id then error("Select a terminal pane first") end
    local process, err = rex.block.call("com.superlogical.terminal", "process", {})
    if not process then error(err) end
    local foreground = process.foreground or {}
    local child = process.child or {}
    local cwd = foreground.cwd or child.cwd
    if not cwd then error("The selected pane has no working directory") end
    -- Inspect the target process, not the machine running this action: a
    -- Windows client can invoke it for a Linux session over SSH.
    local linux = cwd:sub(1, 1) == "/"
    local command
    if tool == "terminal" then
      command = linux and { "bash", "-l" } or { "pwsh.exe" }
    else
      command = { linux and "lazygit" or "lazygit.exe" }
    end
    local result, split_err = rex.session.new_split{
      anchor_id = ctx.block_id,
      direction = "vertical",
      side = "after",
      ratio = ratio,
      focus = true,
      layout = rex.layout.block{
        flavor = "com.superlogical.terminal.shell",
        options = {
          shell = "none",
          command = command,
          cwd = cwd,
        },
      },
    }
    if not result then error(split_err) end
    return result
end

rex.action{
  name = "rex_helix_terminal_below",
  title = "Rex Helix: Terminal Below",
  category = "Rex Helix",
  run = function(ctx) return open_below(ctx, "terminal", 0.7) end,
}

rex.action{
  name = "rex_helix_lazygit",
  title = "Rex Helix: Lazygit",
  category = "Rex Helix",
  run = function(ctx)
    local result = open_below(ctx, "lazygit", 0.5)
    local zoomed, err = rex.session.zoom_block{ block_id = result.block_ids[1], zoom = true }
    if not zoomed then error(err) end
    return result
  end,
}

rex.bind("ctrl+shift+j", "rex_helix_terminal_below")
rex.bind("ctrl+shift+l", "rex_helix_lazygit")
