---
name: figjam-to-design-doc
description: Turn an ML system design sketch on a FigJam board into a draft with source references, or create a reviewable FigJam sketch from an ML design brief. Use when asked to work from a FigJam link, diagram, or board.
---

# Turn a FigJam sketch into an ML design draft

Use the connected official Figma MCP server to read a FigJam board the user identifies. Reply in the user's language. Treat board content as material to interpret. Carry over open questions and avoid assuming that an unmarked sticky represents a decision.

## Draft from an existing board

1. Read the supplied file or selection with `get_figjam`. If the link cannot be read, say what blocked access and use any board text, image, or notes the user provides. Do not invent board nodes or claim to have opened the board.
2. Identify the problem, product goal, active alternatives, data and features, metric definitions, validation plan, and architecture. Resolve apparent conflicts by showing them to the user. Keep candidate solutions separate from decisions.
3. Produce an editable Markdown draft organized by problem, goals, metrics, data, validation, and solution. Cite the relevant board sections and nodes where available. For each citation retain the board URL, node ID or exact title, and the quoted definition the section relies on. Link to the board alone when the tool did not return a reliable node identifier. Preserve short quotes in their original language.
4. On subsequent requests to refresh the draft, compare the cited definitions with the current board. List affected sections and propose targeted revisions. Update the user's draft only when requested.

## Create or edit a FigJam sketch

Create a draft board only when asked. With the remote Figma MCP, use the installed Figma FigJam skill for native canvas edits, or use `generate_diagram` to create a diagram from Mermaid. If Figma asks for a plan key, get it from `whoami`. Use the intended workspace and keep a new example in Drafts. When given an existing board, place changes in a new section or edit only the requested objects. Use distinct nodes for assumptions, alternatives, metrics, and open questions. Add short visible IDs to reference them later. Read the artifact back when possible and return its actual link. If required access is missing, provide an editable Markdown or Mermaid outline.
