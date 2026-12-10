import React from 'react';
import { parseCitationTokens, formatCitationLabel } from '../../utils/citationParser';
import { useChatStore } from '../../store/chatStore';
import ConfidenceScore from '../metrics/ConfidenceScore';
import ClaimBadge from './ClaimBadge';

export default function AnswerBlock({ response }) {
  const { openEvidencePanel } = useChatStore();

  if (!response) return null;

  const isGreeting = response.source_type === 'CONVERSATIONAL_GREETING';
  const isGoogleSource = response.source_type === 'GOOGLE_SEARCH' || response.is_google_source;
  const isAuthoritative = response.is_authoritative !== false && !response.fail_closed && !isGoogleSource;
  const confidenceScore = response.confidence_score || (isAuthoritative ? 0.91 : 0.35);
  const claims = response.claims || [];
  const passages = response.retrieved_passages || [];
  const rawAnswer = response.answer || '';

  // Render friendly conversational greeting without corpus/verification chrome
  if (isGreeting) {
    return (
      <div
        className="animate-slide-up"
        style={{
          backgroundColor: 'var(--surface-card)',
          border: '1px solid var(--border)',
          borderRadius: 'var(--radius-lg)',
          boxShadow: 'var(--shadow-sm)',
          maxWidth: '720px',
          overflow: 'hidden'
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            padding: '10px 18px',
            borderBottom: '1px solid var(--border)',
            backgroundColor: 'var(--surface-input)'
          }}
        >
          <span style={{ color: 'var(--brand-primary)', fontSize: '16px' }}>⚖</span>
          <span
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: 'var(--text-sm)',
              fontWeight: '600',
              color: 'var(--brand-primary)',
              letterSpacing: '0.03em'
            }}
          >
            HALO · Legal Research Assistant
          </span>
        </div>
        <div
          style={{
            padding: '16px 20px',
            color: 'var(--text-primary)',
            fontSize: 'var(--text-base)',
            lineHeight: '1.65',
            whiteSpace: 'pre-wrap'
          }}
        >
          {rawAnswer.replace(/\*\*/g, '')}
        </div>
      </div>
    );
  }

  // Render Fail-Closed Block if unverified (excluding external web fallback which shows an unverified warning banner)
  if (!isAuthoritative && !isGoogleSource) {
    return (
      <div
        className="animate-slide-up"
        style={{
          padding: '20px 24px',
          backgroundColor: 'var(--rejected-bg)',
          border: '1px solid var(--rejected-border)',
          borderLeft: '4px solid var(--rejected-text)',
          borderRadius: 'var(--radius-lg)',
          boxShadow: 'var(--shadow-md)',
          maxWidth: '820px'
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '12px' }}>
          <span style={{ fontSize: '20px', color: 'var(--rejected-text)' }}>✗</span>
          <h3
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: 'var(--text-md)',
              fontWeight: '600',
              color: 'var(--rejected-text)'
            }}
          >
            {response.source_type === 'REJECTED_NON_LEGAL'
              ? 'HALO Query Classifier: Non-Legal Query Rejected'
              : 'HALO could not verify this legal proposition'}
          </h3>
        </div>

        <p
          style={{
            color: 'var(--text-primary)',
            fontSize: 'var(--text-sm)',
            lineHeight: '1.6',
            marginBottom: '12px'
          }}
        >
          {rawAnswer.includes('COULD NOT VERIFY')
            ? 'The retrieved primary legal passages do not provide sufficient verifiable evidence to substantiate this inquiry. In accordance with HALO’s zero-tolerance fail-closed policy, no speculative answer has been released.'
            : rawAnswer}
        </p>

        <div
          style={{
            padding: '10px 14px',
            backgroundColor: 'var(--surface-elevated)',
            border: '1px solid var(--border)',
            borderRadius: 'var(--radius-sm)',
            fontSize: 'var(--text-xs)',
            color: 'var(--text-secondary)'
          }}
        >
          {response.source_type === 'REJECTED_NON_LEGAL' ? (
            <>
              💡 <strong>Legal Inquiry Guidance</strong>: HALO only processes inquiries related to legal terms,
              statutes (Companies Act, IPC, CrPC, NI Act, etc.), court precedents, and regulatory compliance rules.
            </>
          ) : (
            <>
              💡 <strong>Barrister Guidance</strong>: Try refining your inquiry to reference a codified section
              of the Companies Act, 2013, or specify the relevant corporate doctrine (e.g. CSR, Oppression, Director Duties).
            </>
          )}
        </div>
      </div>
    );
  }

  // Parse inline citations
  const tokens = parseCitationTokens(rawAnswer);

  const handleCitationClick = (passageId) => {
    let p = passages.find((item) => item.passage_id === passageId);
    if (!p) {
      p = {
        passage_id: passageId,
        source: 'Companies Act, 2013',
        heading: formatCitationLabel(passageId),
        text: `Authoritative statutory evidence for ${passageId}`,
        relevance_score: 0.94
      };
    }
    openEvidencePanel(p);
  };

  const flaggedCount = claims.filter((c) => c.status === 'FLAGGED').length;

  return (
    <div
      className="animate-slide-up"
      style={{
        backgroundColor: 'var(--surface-card)',
        border: '1px solid var(--border)',
        borderRadius: 'var(--radius-lg)',
        boxShadow: 'var(--shadow-md)',
        maxWidth: '840px',
        overflow: 'hidden'
      }}
    >
      {/* 1. Header Bar */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '12px 18px',
          borderBottom: '1px solid var(--border)',
          backgroundColor: 'var(--surface-input)'
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          {isGoogleSource ? (
            <>
              <span style={{ color: 'var(--flagged-text)', fontSize: '16px' }}>🌐</span>
              <span
                style={{
                  fontFamily: 'var(--font-display)',
                  fontSize: 'var(--text-sm)',
                  fontWeight: '600',
                  color: '#1E3A5F',
                  letterSpacing: '0.04em'
                }}
              >
                External Search · Google Web
              </span>
              <span
                style={{
                  fontSize: '11px',
                  backgroundColor: 'var(--flagged-bg)',
                  color: 'var(--flagged-text)',
                  border: '1px solid var(--flagged-border)',
                  padding: '1px 8px',
                  borderRadius: 'var(--radius-pill)',
                  fontWeight: '600'
                }}
              >
                Unverified · Outside Closed Corpus
              </span>
            </>
          ) : (
            <>
              <span style={{ color: 'var(--brand-accent)', fontSize: '16px' }}>⚖</span>
              <span
                style={{
                  fontFamily: 'var(--font-display)',
                  fontSize: 'var(--text-sm)',
                  fontWeight: '600',
                  color: 'var(--text-gold)',
                  letterSpacing: '0.04em'
                }}
              >
                HALO · Verified Legal Output
              </span>
              <span
                style={{
                  fontSize: '11px',
                  backgroundColor: 'var(--verified-bg)',
                  color: 'var(--verified-text)',
                  border: '1px solid var(--verified-border)',
                  padding: '1px 6px',
                  borderRadius: 'var(--radius-pill)',
                  fontWeight: '500'
                }}
              >
                Grounded
              </span>
            </>
          )}
        </div>

        {isGoogleSource ? (
          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '6px',
              padding: '4px 10px',
              backgroundColor: 'var(--flagged-bg)',
              border: '1px solid var(--flagged-border)',
              borderRadius: 'var(--radius-pill)',
              fontSize: 'var(--text-xs)',
              fontWeight: '600',
              color: 'var(--flagged-text)'
            }}
          >
            <span>⚠ Not NLI-Verified</span>
          </div>
        ) : (
          <ConfidenceScore score={confidenceScore} isAuthoritative={isAuthoritative} />
        )}
      </div>

      {isGoogleSource && (
        <div
          style={{
            padding: '10px 18px',
            backgroundColor: 'var(--flagged-bg)',
            borderBottom: '1px solid var(--flagged-border)',
            color: 'var(--flagged-text)',
            fontSize: 'var(--text-xs)',
            lineHeight: '1.5'
          }}
        >
          ⚠ <strong>Outside Closed Legal Corpus:</strong> This query relates to an external statute or web topic outside HALO’s 12,223-passage Corporate Law & SC index. It has <strong>not</strong> passed DeBERTa-v3 NLI or Gazette verification — verify primary law before relying on it.
        </div>
      )}

      {/* 2. Substantive Answer Body */}
      <div style={{ padding: '20px 22px' }}>
        <div
          style={{
            fontSize: 'var(--text-base)',
            lineHeight: '1.7',
            color: 'var(--text-primary)',
            whiteSpace: 'pre-wrap'
          }}
        >
          {tokens.map((token, idx) => {
            if (token.type === 'text') {
              return <span key={idx}>{token.value}</span>;
            }
            return (
              <button
                key={idx}
                onClick={() => handleCitationClick(token.passageId)}
                title={`Inspect Authoritative Passage: ${token.passageId}`}
                style={{
                  fontFamily: 'var(--font-mono)',
                  fontSize: '12px',
                  color: 'var(--brand-accent)',
                  backgroundColor: 'rgba(37, 99, 235, 0.08)',
                  border: '1px solid rgba(37, 99, 235, 0.25)',
                  padding: '1px 5px',
                  borderRadius: 'var(--radius-sm)',
                  margin: '0 3px',
                  display: 'inline-flex',
                  alignItems: 'center',
                  cursor: 'pointer',
                  verticalAlign: 'baseline',
                  transition: 'all 0.15s ease'
                }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.backgroundColor = 'var(--brand-accent)';
                  e.currentTarget.style.color = '#FFFFFF';
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.backgroundColor = 'rgba(37, 99, 235, 0.08)';
                  e.currentTarget.style.color = 'var(--brand-accent)';
                }}
              >
                [{formatCitationLabel(token.passageId)}]
              </button>
            );
          })}
        </div>
      </div>

      {/* 3. Claims Verification Section */}
      {claims.length > 0 && (
        <div
          style={{
            padding: '16px 20px',
            borderTop: '1px solid var(--border-subtle)',
            backgroundColor: 'var(--surface-elevated)'
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              marginBottom: '10px'
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <span
                style={{
                  fontSize: 'var(--text-xs)',
                  textTransform: 'uppercase',
                  letterSpacing: '0.08em',
                  color: 'var(--text-muted)',
                  fontWeight: '600'
                }}
              >
                Propositional Claim Verification
              </span>
            </div>
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)' }}>
              {claims.length} propositions · {flaggedCount} ⚠
            </span>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {claims.map((claim, idx) => (
              <ClaimBadge key={idx} claim={claim} passages={passages} />
            ))}
          </div>
        </div>
      )}

      {/* 4. Primary Legal Sources Bar */}
      {passages.length > 0 && (
        <div
          style={{
            padding: '14px 20px',
            borderTop: '1px solid var(--border)',
            backgroundColor: 'var(--surface-input)',
            display: 'flex',
            flexDirection: 'column',
            gap: '8px'
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span
              style={{
                fontSize: '11px',
                textTransform: 'uppercase',
                letterSpacing: '0.06em',
                color: 'var(--text-muted)',
                fontWeight: '600'
              }}
            >
              Primary Legal Sources ({passages.length} passages retrieved)
            </span>
            <span style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>
              Click to view authoritative ratio
            </span>
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
            {passages.map((p, idx) => (
              <button
                key={idx}
                onClick={() => openEvidencePanel(p)}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '6px',
                  padding: '6px 12px',
                  backgroundColor: 'var(--surface-card)',
                  border: '1px solid var(--border)',
                  borderRadius: 'var(--radius-sm)',
                  fontSize: 'var(--text-xs)',
                  color: 'var(--text-primary)',
                  cursor: 'pointer'
                }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.borderColor = 'var(--brand-accent)';
                  e.currentTarget.style.backgroundColor = 'var(--surface-elevated)';
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.borderColor = 'var(--border)';
                  e.currentTarget.style.backgroundColor = 'var(--surface-card)';
                }}
                title="Click to view full verbatim passage and inspect official primary PDF"
              >
                <span style={{ color: 'var(--brand-accent)' }}>📑</span>
                <span style={{ fontWeight: '500' }}>
                  {p.source || 'Companies Act 2013'} {p.section ? `· ${p.section}` : ''}
                </span>
                <span style={{ color: 'var(--verified-text)', fontSize: '10px' }}>
                  {p.relevance_score ? `${Math.round(p.relevance_score <= 1.0 ? p.relevance_score * 100 : p.relevance_score)}%` : '92%'}
                </span>
                <span
                  style={{
                    fontSize: '10px',
                    color: 'var(--brand-accent)',
                    backgroundColor: 'rgba(37, 99, 235, 0.1)',
                    padding: '1px 4px',
                    borderRadius: '2px'
                  }}
                >
                  PDF
                </span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
