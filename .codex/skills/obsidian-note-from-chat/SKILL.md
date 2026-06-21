---
name: obsidian-note-from-chat
description: >-
  Extract key knowledge points from a conversation and organize
  them into an Obsidian-compatible Markdown note. Removes
  dialogue filler and conversational artifacts, retains only
  structured technical content. Output is a standalone .md file
  ready to drop into any Obsidian vault.
  
  Apply this skill when the user says something like:
  - "organize this conversation into a note"
  - "turn this into Obsidian notes"
  - "extract key points from our discussion"
  - "make a knowledge doc from this chat"
  - any request to convert conversation history to notes
---

# Obsidian Note from Chat

Extract structured, self-contained knowledge from a conversation and write it as an Obsidian-ready Markdown note.

## Core Principles

- **Content-first**: Remove greetings, acknowledgements, confirmations, meta-discussion.
- **Structure enables skim-reading**: Headers, tables, and lists must be the primary navigation mechanism.
- **Self-contained**: No references to the conversation itself. The note must make sense to a new reader.
- **Obsidian-native formatting**: `#`/`##`/`###` headers, `---` dividers, fenced code blocks, Markdown tables.

## When to Trigger

Trigger phrases include:
- "整理我们的对话为笔记" / "把以上内容整理成笔记"
- "turn this into a note" / "extract key points" / "document our discussion"

## Extraction Algorithm

### Step 1: Classify turns
- **KNOWLEDGE**: Technical info, decisions, rationale, code patterns.
- **METADISCUSSION**: Clarifying questions, confirmations, planning.
- **FILLER**: Greetings, small talk, pleasantries. Discard.

### Step 2: Extract blocks
- One concept per block, mind-map structure (not chronological)
- Preserve code, CLI commands, config verbatim
- Preserve specific names: libraries, tools, APIs, versions
- Preserve comparative statements

### Step 3: Organize into hierarchy
- Concept-driven outline, not conversation-order-driven
- Typical sections: Concepts, Comparison Tables, Decisions, Implementation, Pitfalls, References

### Step 4: Prune
- Remove any sentence that could be deleted without information loss
- Remove conversational filler

## Output Format

- **File**: Path suggested by user, or `docs/<topic>.md` relative to workspace root.
- **No YAML frontmatter** unless requested.
- **UTF-8 without BOM, LF line endings**.

## Quality Standards

1. **No conversational artifacts**: No "as I mentioned", "you asked about". Pure declarative.
2. **Headers tell the story**: Headers alone should convey the scope.
3. **Tables over walls of text**: 2+ items x 2+ attributes = table.
4. **Code blocks are runnable**: Copy-paste-ready, no truncation.
5. **One file, one topic**: Split across multiple files if conversation spans distinct topics.

## Reference Output

Example output from this skill:
- `E:\111 document\MatAgent\docs\agent-architecture-notes.md`