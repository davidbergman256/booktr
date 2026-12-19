// BookTr — šablona knihy (preambule; obsah se připojuje programově)
#let small-page = "{{PAPER}}" == "a5"
#let margins = if small-page { (x: 14.5mm, y: 17.5mm) } else { (x: 20mm, y: 22mm) }
#set page(paper: "{{PAPER}}", margin: margins, numbering: "1")
#set text(lang: "cs", size: {{FONT_SIZE}}pt, hyphenate: true)
#set par(justify: true, first-line-indent: 1.2em, spacing: 0.65em, leading: 0.58em)
#set smartquote(enabled: true)
#set footnote.entry(clearance: 0.8em, gap: 0.4em, indent: 1em)
#show footnote.entry: set text(size: calc.max(11pt, {{FONT_SIZE}}pt * 0.8))

// Keep short tables together so a page turn cannot strand a note before its row.
#let book-table(columns, ..cells) = context {
  set par(justify: false, first-line-indent: 0pt)
  set text(size: 0.88em)
  set table.cell(breakable: false)
  let grid = table(columns: columns, stroke: 0.4pt + luma(175), inset: 0.35em, ..cells)
  let size = measure(grid, width: page.width - 2 * margins.x)
  block(width: 100%, breakable: size.height > 0.8 * (page.height - 2 * margins.y), grid)
}

// Kapitoly: nová stránka, titulek na střed, odsazení
#show heading.where(level: 1): it => {
  pagebreak(weak: true)
  v(if small-page { 1.25em } else { 2em })
  let heading-size = calc.min(1.35 * {{FONT_SIZE}}pt, if small-page { 28pt } else { 32pt })
  align(center, text(size: heading-size, hyphenate: false, weight: "bold", it.body))
  v(if small-page { 0.8em } else { 1.5em })
}
