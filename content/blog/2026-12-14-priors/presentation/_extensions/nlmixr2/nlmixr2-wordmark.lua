-- nlmixr2-wordmark.lua -- render every nlmixr2 wordmark like the logo:
-- "nlmix" in navy, "r" and a superscript "2" in red.
--
-- CSS cannot colour part of a word, so the split happens here.  Any of the
-- spellings decks have used are rewritten the same way:
--
--   [nlmixr2]{.nlmixr}
--   [nlmixr^2^]{.nlmixr}
--   [nlmixr]{.nlmixr}[^2^]{.nlmixr}
--
-- into  <span class="nlmixr">nlmix</span><span class="red">r<sup>2</sup></span>
-- Titles, subtitles and the institute line are metadata; pandoc walks the
-- metadata with the same filter, so they are covered too.

local function wordmark()
  return {
    pandoc.Span({ pandoc.Str("nlmix") }, pandoc.Attr("", { "nlmixr" })),
    pandoc.Span({ pandoc.Str("r"), pandoc.Superscript({ pandoc.Str("2") }) },
                pandoc.Attr("", { "red" })),
  }
end

local function isMark(el)
  return el.t == "Span" and el.classes:includes("nlmixr")
end

-- "nlmixr2" / "nlmixr" + ^2^ inside one span -> true; bare "nlmixr" -> "bare"
local function kind(span)
  local txt = pandoc.utils.stringify(span.content)
  if txt == "nlmixr2" then return true end
  if txt == "nlmixr" then return "bare" end
  return false
end

local function isSup2(el)
  if el.t == "Superscript" then
    return pandoc.utils.stringify(el.content) == "2"
  end
  if el.t == "Span" and #el.content == 1 and el.content[1].t == "Superscript" then
    return pandoc.utils.stringify(el.content[1].content) == "2"
  end
  return false
end

function Inlines(inlines)
  local out = pandoc.List()
  local i = 1
  while i <= #inlines do
    local el = inlines[i]
    local k = isMark(el) and kind(el)
    if k == true then
      out:extend(wordmark())
    elseif k == "bare" and inlines[i + 1] and isSup2(inlines[i + 1]) then
      out:extend(wordmark())
      i = i + 1                    -- the separate ^2^ is now part of the mark
    else
      out:insert(el)
    end
    i = i + 1
  end
  return out
end
