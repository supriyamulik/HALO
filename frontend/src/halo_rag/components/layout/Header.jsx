import React from 'react';
import { useNavigate } from 'react-router-dom';
import { useChatStore } from '../../store/chatStore';

export default function Header({ onToggleClassicSearch }) {
  const { corpusStats } = useChatStore();
  const navigate = useNavigate();

  return (
    <header
      style={{
        height: '60px',
        backgroundColor: 'var(--surface-sidebar)',
        borderBottom: '1px solid var(--border)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        padding: '0 24px',
        zIndex: 20
      }}
    >
      {/* Left: Branding */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
        <div
          style={{
            width: '34px',
            height: '34px',
            borderRadius: 'var(--radius-md)',
            backgroundColor: 'rgba(30, 58, 95, 0.08)',
            border: '1px solid var(--border-strong)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            color: 'var(--brand-primary)',
            fontSize: '18px'
          }}
        >
          ⚖
        </div>

        <div>
          <div style={{ display: 'flex', alignItems: 'baseline', gap: '8px' }}>
            <span
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: 'var(--text-lg)',
                color: 'var(--brand-primary)',
                fontWeight: '700',
                letterSpacing: '0.04em'
              }}
            >
              HALO
            </span>
            <span
              style={{
                fontSize: 'var(--text-xs)',
                color: 'var(--text-secondary)',
                fontWeight: '500',
                letterSpacing: '0.08em',
                textTransform: 'uppercase'
              }}
            >
              Nyaya Sahayak
            </span>
          </div>
        </div>
      </div>

      {/* Right: Active Corpus Status + Navigation */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            padding: '5px 12px',
            backgroundColor: 'var(--surface-card)',
            border: '1px solid var(--border)',
            borderRadius: 'var(--radius-pill)',
            fontSize: 'var(--text-xs)'
          }}
        >
          <div
            style={{
              width: '8px',
              height: '8px',
              borderRadius: '50%',
              backgroundColor: 'var(--verified-text)'
            }}
            className="animate-pulse-glow"
          />
          <span style={{ color: 'var(--verified-text)', fontWeight: '600' }}>
            Corpus Active
          </span>
          <span style={{ color: 'var(--text-muted)' }}>|</span>
          <span style={{ color: 'var(--text-secondary)' }}>
            {(corpusStats?.total_passages || 12223).toLocaleString()} passages indexed
          </span>
        </div>

        {onToggleClassicSearch && (
          <button
            type="button"
            onClick={onToggleClassicSearch}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              padding: '6px 12px',
              backgroundColor: 'var(--surface-card)',
              border: '1px solid var(--border)',
              borderRadius: 'var(--radius-sm)',
              color: 'var(--text-secondary)',
              fontSize: 'var(--text-xs)',
              cursor: 'pointer'
            }}
          >
            <span>🔍 Classic View</span>
          </button>
        )}

        <button
          type="button"
          onClick={() => navigate('/dashboard')}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '6px',
            padding: '6px 14px',
            backgroundColor: 'var(--brand-primary)',
            border: '1px solid var(--brand-primary)',
            borderRadius: 'var(--radius-sm)',
            color: '#FFFFFF',
            fontSize: 'var(--text-xs)',
            fontWeight: '600',
            cursor: 'pointer',
            boxShadow: 'var(--shadow-sm)'
          }}
        >
          <span>← Back to Dashboard</span>
        </button>
      </div>
    </header>
  );
}
