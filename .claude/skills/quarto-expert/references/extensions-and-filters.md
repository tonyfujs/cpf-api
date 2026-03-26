# Quarto Extensions and Lua Filters

## Installing Extensions

```bash
quarto add quarto-ext/fontawesome       # shortcode extension
quarto add quarto-ext/lightbox          # image lightbox
quarto add quarto-ext/attribution       # slide attribution footer
quarto install extension coatless/quarto-webr  # WebR (R in browser)
```

Extensions install into `_extensions/` in the project root. Commit this directory.

## Using Shortcode Extensions

After installing:
```markdown
{{< fa thumbs-up >}}          <!-- fontawesome icon -->
{{< video https://youtu.be/xyz >}}   <!-- video embed (built-in) -->
{{< include _fragment.qmd >}}        <!-- include another file (built-in) -->
```

## Writing Lua Filters

Lua filters manipulate the Pandoc AST before rendering. Place in project root or `_extensions/`.

### Basic filter structure
```lua
-- my-filter.lua
function Header(el)
  -- Add a class to every H2
  if el.level == 2 then
    el.classes:insert("section-header")
  end
  return el
end

function Str(el)
  -- Replace text
  if el.text == "TODO" then
    return pandoc.Strong(pandoc.Str("TODO"))
  end
end
```

Register in YAML:
```yaml
filters:
  - my-filter.lua
```

### Useful Pandoc AST node types
| Type | Use |
|------|-----|
| `Header` | Headings (has `.level`, `.content`, `.attr`) |
| `Para` | Paragraphs |
| `CodeBlock` | Fenced code blocks (has `.attr`, `.text`) |
| `Div` | Generic block div (has `.attr`, `.content`) |
| `Span` | Inline span (has `.attr`, `.content`) |
| `Image` | Images (has `.src`, `.caption`, `.attr`) |
| `Link` | Links |
| `Str` | Raw string |

### Accessing metadata in filters
```lua
function Meta(meta)
  local title = pandoc.utils.stringify(meta.title)
  -- modify meta fields
  meta.newfield = pandoc.MetaString("value")
  return meta
end
```

### Conditional filter logic by format
```lua
function CodeBlock(el)
  if quarto.doc.is_format("html") then
    -- HTML-specific transformation
  elseif quarto.doc.is_format("revealjs") then
    -- Slide-specific
  end
  return el
end
```

## Custom Shortcodes (Lua)

```lua
-- _extensions/myshortcode/myshortcode.lua
return {
  ['myshortcode'] = function(args, kwargs, meta)
    local label = pandoc.utils.stringify(args[1] or "default")
    return pandoc.RawInline('html', '<span class="custom">' .. label .. '</span>')
  end
}
```

## Extension `_extension.yml` structure

```yaml
title: My Extension
author: Author
version: 1.0.0
quarto-required: ">=1.3.0"
contributes:
  shortcodes:
    - myshortcode.lua
  filters:
    - myfilter.lua
  format:
    html:
      css: styles.css
```
