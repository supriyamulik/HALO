import { useState } from "react";
import {
  Sparkles,
  BookOpen,
  Scale,
  CheckCircle2,
  FileText,
  Copy,
  Check,
  ShieldCheck,
} from "lucide-react";
import "./StructuredAnswer.css";

/**
 * Formats inline text: **bold**, *italic*, `code`, and statutory references
 */
function formatInlineText(text) {
  if (!text) return null;

  // Split on bold (**...**), italic (*...*), or code (`...`)
  const parts = text.split(/(\*\*.*?\*\*|\*[^*]+?\*|`[^`]+?`)/g);

  return parts.map((part, idx) => {
    if (!part) return null;

    if (part.startsWith("**") && part.endsWith("**")) {
      return (
        <strong key={idx} className="sa-bold">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("*") && part.endsWith("*") && !part.startsWith("**")) {
      return (
        <em key={idx} className="sa-italic">
          {part.slice(1, -1)}
        </em>
      );
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code key={idx} className="sa-code">
          {part.slice(1, -1)}
        </code>
      );
    }

    return part;
  });
}

/**
 * Parses raw text lines into blocks: paragraphs, bullet lists, ordered lists
 */
function parseContentBlocks(contentLines) {
  const blocks = [];
  let currentList = null;
  let currentParagraph = [];

  const flushParagraph = () => {
    if (currentParagraph.length > 0) {
      const text = currentParagraph.join(" ").trim();
      if (text) {
        blocks.push({ type: "paragraph", text });
      }
      currentParagraph = [];
    }
  };

  const flushList = () => {
    if (currentList) {
      blocks.push(currentList);
      currentList = null;
    }
  };

  for (let i = 0; i < contentLines.length; i++) {
    const rawLine = contentLines[i];
    const line = rawLine.trim();

    if (!line) {
      flushParagraph();
      flushList();
      continue;
    }

    // Check bullet list item (- or *)
    const bulletMatch = line.match(/^[-*•]\s+(.*)$/);
    if (bulletMatch) {
      flushParagraph();
      if (!currentList || currentList.type !== "bullet") {
        flushList();
        currentList = { type: "bullet", items: [] };
      }
      currentList.items.push(bulletMatch[1]);
      continue;
    }

    // Check numbered list item (1. or 1) )
    const numberedMatch = line.match(/^(\d+)[\.\)]\s+(.*)$/);
    if (numberedMatch) {
      flushParagraph();
      if (!currentList || currentList.type !== "numbered") {
        flushList();
        currentList = { type: "numbered", items: [] };
      }
      currentList.items.push(numberedMatch[2]);
      continue;
    }

    // Otherwise standard paragraph line
    flushList();
    currentParagraph.push(line);
  }

  flushParagraph();
  flushList();

  return blocks;
}

/**
 * Classifies section type by title keywords
 */
function classifySection(title) {
  const t = title.toLowerCase();
  if (t.includes("executive") || t.includes("summary") || t.includes("overview") || t.includes("takeaway")) {
    return {
      type: "summary",
      label: "EXECUTIVE SUMMARY",
      icon: Sparkles,
      colorClass: "sa-section--summary",
    };
  }
  if (t.includes("statutory") || t.includes("framework") || t.includes("provision") || t.includes("mandate") || t.includes("act") || t.includes("section")) {
    return {
      type: "statutory",
      label: "STATUTORY FRAMEWORK",
      icon: BookOpen,
      colorClass: "sa-section--statutory",
    };
  }
  if (t.includes("judicial") || t.includes("precedent") || t.includes("precedents") || t.includes("analysis") || t.includes("case") || t.includes("court") || t.includes("doctrine")) {
    return {
      type: "judicial",
      label: "JUDICIAL PRECEDENTS & ANALYSIS",
      icon: Scale,
      colorClass: "sa-section--judicial",
    };
  }
  if (t.includes("conclusion") || t.includes("compliance") || t.includes("implication") || t.includes("implications") || t.includes("directive") || t.includes("recommendation")) {
    return {
      type: "conclusion",
      label: "CONCLUSION & COMPLIANCE",
      icon: CheckCircle2,
      colorClass: "sa-section--conclusion",
    };
  }
  return {
    type: "general",
    label: "LEGAL ANALYSIS",
    icon: FileText,
    colorClass: "sa-section--general",
  };
}

/**
 * Parses markdown into structured legal sections
 */
function parseAnswerStructure(text) {
  if (!text) return [];

  const lines = text.split("\n");
  const sections = [];
  let currentSection = null;

  for (let i = 0; i < lines.length; i++) {
    const rawLine = lines[i];
    const line = rawLine.trim();

    // Check for markdown headers (#, ##, ###) or bold heading like **Section Title:**
    const headerMatch = line.match(/^#{1,4}\s+(.+)$/);
    const boldHeaderMatch = !headerMatch && line.match(/^\*\*([^*]+)\*\*:?$/);

    if (headerMatch || boldHeaderMatch) {
      if (currentSection) {
        sections.push(currentSection);
      }
      const rawTitle = headerMatch ? headerMatch[1].trim() : boldHeaderMatch[1].trim();
      const meta = classifySection(rawTitle);
      currentSection = {
        title: rawTitle,
        meta,
        lines: [],
      };
      continue;
    }

    if (currentSection) {
      currentSection.lines.push(rawLine);
    } else {
      // Content before any header
      if (line) {
        const meta = classifySection("Overview");
        currentSection = {
          title: "Executive Overview",
          meta,
          lines: [rawLine],
        };
      }
    }
  }

  if (currentSection) {
    sections.push(currentSection);
  }

  // Fallback: If no headers were detected at all, format as plain structured blocks
  if (sections.length === 0) {
    const meta = classifySection("Executive Summary");
    sections.push({
      title: "Synthesized Legal Analysis",
      meta,
      lines: text.split("\n"),
    });
  }

  // Parse blocks for each section
  return sections.map((sec) => ({
    ...sec,
    blocks: parseContentBlocks(sec.lines),
  }));
}

export default function StructuredAnswer({ answerText }) {
  const [copied, setCopied] = useState(false);

  if (!answerText) return null;

  const sections = parseAnswerStructure(answerText);

  const handleCopy = () => {
    // Strip markdown formatting for clean clipboard copy
    const cleanText = answerText
      .replace(/#{1,6}\s+/g, "")
      .replace(/\*\*/g, "")
      .trim();

    navigator.clipboard?.writeText(cleanText).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  };

  return (
    <div className="structured-answer-container">
      {/* ── Action Header Bar ── */}
      <div className="sa-header-bar">
        <div className="sa-header-left">
          <div className="sa-badge-grounded">
            <ShieldCheck size={14} className="sa-grounded-icon" />
            <span>Grounded Legal Synthesis</span>
          </div>
          <span className="sa-sections-count">
            {sections.length} {sections.length === 1 ? "Section" : "Structured Sections"}
          </span>
        </div>

        <button
          type="button"
          className="sa-copy-btn"
          onClick={handleCopy}
          title="Copy synthesized answer to clipboard"
          id="sa-copy-answer-btn"
        >
          {copied ? (
            <>
              <Check size={14} className="sa-copy-check" />
              <span>Copied!</span>
            </>
          ) : (
            <>
              <Copy size={14} />
              <span>Copy Synthesis</span>
            </>
          )}
        </button>
      </div>

      {/* ── Structured Sections ── */}
      <div className="sa-sections-wrapper">
        {sections.map((section, sIdx) => {
          const Icon = section.meta.icon;
          const isSummary = section.meta.type === "summary";

          return (
            <article
              key={sIdx}
              className={`sa-section ${section.meta.colorClass} ${
                isSummary ? "sa-section--featured" : ""
              }`}
            >
              {/* Section Header */}
              <div className="sa-section-header">
                <div className="sa-section-icon-box">
                  <Icon size={16} />
                </div>
                <div className="sa-section-title-wrap">
                  <span className="sa-section-pill">{section.meta.label}</span>
                  <h3 className="sa-section-title">{section.title}</h3>
                </div>
              </div>

              {/* Section Content Blocks */}
              <div className="sa-section-body">
                {section.blocks.map((block, bIdx) => {
                  if (block.type === "paragraph") {
                    return (
                      <p key={bIdx} className="sa-paragraph">
                        {formatInlineText(block.text)}
                      </p>
                    );
                  }

                  if (block.type === "bullet") {
                    return (
                      <ul key={bIdx} className="sa-bullet-list">
                        {block.items.map((item, iIdx) => (
                          <li key={iIdx} className="sa-bullet-item">
                            <span className="sa-bullet-marker" aria-hidden="true" />
                            <div className="sa-bullet-content">
                              {formatInlineText(item)}
                            </div>
                          </li>
                        ))}
                      </ul>
                    );
                  }

                  if (block.type === "numbered") {
                    return (
                      <ol key={bIdx} className="sa-numbered-list">
                        {block.items.map((item, iIdx) => (
                          <li key={iIdx} className="sa-numbered-item">
                            <span className="sa-numbered-index">{iIdx + 1}</span>
                            <div className="sa-numbered-content">
                              {formatInlineText(item)}
                            </div>
                          </li>
                        ))}
                      </ol>
                    );
                  }

                  return null;
                })}
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
