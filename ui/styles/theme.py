"""Custom CSS and visual design tokens preserving Community Finance's identity."""

from __future__ import annotations

import streamlit as st

from community_finance.core.models import TextSize

COLORS = {
    "primary": "#0D6E6E",
    "primary_dark": "#095858",
    "primary_soft": "#EAF5F4",
    "bg": "#F6F8F7",
    "card": "#FFFFFF",
    "border": "#DDE5E3",
    "text": "#0F2422",
    "muted": "#475E5B",
    "amber_bg": "#FFFBEB",
    "amber_border": "#FCD34D",
    "amber_text": "#92400E",
    "red_bg": "#FEF2F2",
    "red_border": "#FCA5A5",
    "red_text": "#991B1B",
    "teal_bg": "#ECFDF5",
    "teal_border": "#6EE7B7",
}


def get_theme_css(text_size: TextSize = "normal") -> str:
    """Return CSS string tuned for normal or large accessible text scale."""
    base_px = "20px" if text_size == "large" else "16px"
    hero_num_size = "3.4rem" if text_size == "large" else "2.9rem"
    metric_num_size = "1.75rem" if text_size == "large" else "1.45rem"

    return f"""
    <style>
      :root {{
        --cf-primary: {COLORS['primary']};
        --cf-primary-dark: {COLORS['primary_dark']};
        --cf-primary-soft: {COLORS['primary_soft']};
        --cf-bg: {COLORS['bg']};
        --cf-card: {COLORS['card']};
        --cf-border: {COLORS['border']};
        --cf-text: {COLORS['text']};
        --cf-muted: {COLORS['muted']};
        --cf-font: 'Plus Jakarta Sans', 'Noto Sans Kannada', 'Noto Sans Devanagari', system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
      }}

      html, body, [data-testid="stAppViewContainer"] {{
        background-color: var(--cf-bg) !important;
        color: var(--cf-text) !important;
        font-family: var(--cf-font) !important;
        font-size: {base_px};
      }}

      [data-testid="stHeader"] {{
        background-color: rgba(246, 248, 247, 0.92) !important;
        backdrop-filter: blur(6px);
      }}

      [data-testid="stSidebar"] {{
        background-color: #FFFFFF !important;
        border-right: 1px solid var(--cf-border);
      }}

      .main .block-container {{
        max-width: 960px !important;
        padding-top: 1.5rem !important;
        padding-bottom: 3rem !important;
      }}

      /* Hide default Streamlit footer noise */
      footer {{visibility: hidden;}}

      .tabular-nums {{
        font-variant-numeric: tabular-nums;
      }}

      /* Accessible rounded buttons */
      div.stButton > button, div.stDownloadButton > button {{
        min-height: 48px;
        border-radius: 12px;
        font-weight: 700;
        border: 1.5px solid #CBD5E1;
        transition: all 0.15s ease;
      }}

      div.stButton > button[kind="primary"] {{
        background-color: var(--cf-primary) !important;
        border-color: var(--cf-primary) !important;
        color: #FFFFFF !important;
      }}

      div.stButton > button[kind="primary"]:hover {{
        background-color: var(--cf-primary-dark) !important;
        border-color: var(--cf-primary-dark) !important;
      }}

      div.stButton > button:hover {{
        border-color: var(--cf-primary);
      }}

      /* Cards & Badges */
      .cf-header-bar {{
        background: #FFFFFF;
        border: 1px solid var(--cf-border);
        border-radius: 16px;
        padding: 0.85rem 1.1rem;
        margin-bottom: 1rem;
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 0.75rem;
      }}

      .cf-brand {{
        display: flex;
        align-items: center;
        gap: 0.65rem;
      }}

      .cf-logo-box {{
        width: 40px;
        height: 40px;
        border-radius: 12px;
        background: var(--cf-primary);
        color: #FFFFFF;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        font-weight: 800;
        font-size: 1.1rem;
      }}

      .cf-pill {{
        display: inline-flex;
        align-items: center;
        gap: 0.35rem;
        padding: 0.25rem 0.7rem;
        border-radius: 999px;
        font-size: 0.8rem;
        font-weight: 700;
        border: 1px solid var(--cf-border);
        background: var(--cf-bg);
        color: var(--cf-text);
      }}

      .cf-pill-teal {{
        background: var(--cf-primary-soft);
        border-color: #99D5CF;
        color: var(--cf-primary-dark);
      }}

      .cf-pill-demo {{
        background: #FEF3C7;
        border-color: #FCD34D;
        color: #92400E;
      }}

      .cf-card {{
        background: #FFFFFF;
        border: 1px solid var(--cf-border);
        border-radius: 16px;
        padding: 1.15rem 1.25rem;
        margin-bottom: 0.85rem;
      }}

      .cf-hero-card {{
        border-radius: 18px;
        border: 2px solid;
        padding: 1.35rem 1.4rem;
        margin-bottom: 1rem;
      }}

      .cf-hero-low {{
        background: {COLORS['red_bg']};
        border-color: {COLORS['red_border']};
      }}

      .cf-hero-careful {{
        background: {COLORS['amber_bg']};
        border-color: {COLORS['amber_border']};
      }}

      .cf-hero-okay {{
        background: {COLORS['primary_soft']};
        border-color: #79C7BE;
      }}

      .cf-status-badge {{
        display: inline-block;
        padding: 0.28rem 0.75rem;
        border-radius: 8px;
        font-size: 0.82rem;
        font-weight: 800;
        color: #FFFFFF;
      }}

      .cf-badge-low {{ background: #B91C1C; }}
      .cf-badge-careful {{ background: #B45309; }}
      .cf-badge-okay {{ background: #0D6E6E; }}

      .cf-hero-number {{
        font-size: {hero_num_size};
        font-weight: 800;
        line-height: 1.05;
        margin-top: 0.55rem;
        font-variant-numeric: tabular-nums;
      }}

      .cf-hero-title {{
        font-size: 1.28rem;
        font-weight: 800;
        margin-top: 0.25rem;
        color: var(--cf-text);
      }}

      .cf-stat-tile {{
        background: #FFFFFF;
        border: 1px solid var(--cf-border);
        border-radius: 14px;
        padding: 0.95rem 1.05rem;
        margin-bottom: 0.65rem;
      }}

      .cf-stat-label {{
        font-size: 0.84rem;
        font-weight: 700;
        color: var(--cf-muted);
        margin-bottom: 0.25rem;
      }}

      .cf-stat-value {{
        font-size: {metric_num_size};
        font-weight: 800;
        color: var(--cf-text);
        font-variant-numeric: tabular-nums;
      }}

      .cf-notice-banner {{
        background: #FFFFFF;
        border: 1px solid var(--cf-border);
        border-left: 4px solid var(--cf-primary);
        border-radius: 12px;
        padding: 0.75rem 1rem;
        font-size: 0.88rem;
        color: var(--cf-muted);
        margin-bottom: 0.85rem;
      }}

      .cf-demo-banner {{
        background: #FFFBEB;
        border: 1px solid #FCD34D;
        border-left: 4px solid #D97706;
        border-radius: 12px;
        padding: 0.65rem 1rem;
        font-size: 0.88rem;
        font-weight: 700;
        color: #92400E;
        margin-bottom: 0.85rem;
      }}

      .cf-tx-row {{
        background: #FFFFFF;
        border: 1px solid var(--cf-border);
        border-radius: 12px;
        padding: 0.75rem 1rem;
        margin-bottom: 0.5rem;
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 0.75rem;
      }}

      .cf-progress-track {{
        width: 100%;
        height: 12px;
        background: #E2E8F0;
        border-radius: 999px;
        overflow: hidden;
        margin-top: 0.45rem;
      }}

      .cf-progress-fill {{
        height: 100%;
        border-radius: 999px;
      }}

      .cf-mode-card {{
        background: #FFFFFF;
        border: 2px solid var(--cf-border);
        border-radius: 16px;
        padding: 1rem 1.1rem;
        margin-bottom: 0.65rem;
      }}

      .cf-mode-card-active {{
        background: var(--cf-primary-soft);
        border-color: var(--cf-primary);
      }}

      .cf-upcoming-tag {{
        display: inline-block;
        padding: 0.2rem 0.6rem;
        border-radius: 999px;
        background: #F1F5F9;
        color: #475569;
        font-size: 0.76rem;
        font-weight: 700;
        border: 1px solid #CBD5E1;
      }}
    </style>
    """


def inject_custom_css(text_size: TextSize = "normal") -> None:
    """Inject Community Finance theme CSS into the active Streamlit page."""
    st.markdown(get_theme_css(text_size), unsafe_allow_html=True)
