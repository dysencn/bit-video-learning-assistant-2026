// Inline so the illustration follows the same palette as the surrounding login page.
export const loginIllustration = `<svg class="login-illustration" viewBox="0 0 620 316" fill="none" aria-hidden="true" focusable="false">
  <defs>
    <pattern id="login-art-dots" width="14" height="14" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1" fill="var(--accent)" opacity=".19"/>
    </pattern>
    <linearGradient id="login-art-paper" x1="0" y1="0" x2="1" y2="1" gradientUnits="objectBoundingBox">
      <stop stop-color="var(--surface)"/>
      <stop offset="1" stop-color="var(--surface-2)"/>
    </linearGradient>
    <linearGradient id="login-art-accent" x1="0" y1="0" x2="1" y2="1" gradientUnits="objectBoundingBox">
      <stop stop-color="var(--accent-fill)"/>
      <stop offset="1" stop-color="var(--accent-end)"/>
    </linearGradient>
    <radialGradient id="login-art-halo">
      <stop stop-color="var(--accent-line)" stop-opacity=".65"/>
      <stop offset="1" stop-color="var(--accent-line)" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <ellipse cx="318" cy="160" rx="275" ry="153" fill="url(#login-art-halo)"/>
  <rect x="33" y="18" width="554" height="272" rx="31" fill="url(#login-art-dots)"/>
  <path d="M44 197C92 116 224 54 344 43c84-8 172 9 230 65M70 256c72 36 177 46 284 24 111-23 195-68 222-118" stroke="var(--accent)" stroke-opacity=".37" stroke-width="1.3" stroke-dasharray="3 8" stroke-linecap="round"/>
  <path d="M39 173v16m-8-8h16M393 24v14m-7-7h14M584 204v16m-8-8h16" stroke="var(--accent)" stroke-width="1.5" stroke-linecap="round" opacity=".65"/>
  <circle cx="218" cy="65" r="5" stroke="var(--accent)" opacity=".65"/>
  <circle cx="77" cy="236" r="4" fill="var(--accent)" opacity=".65"/>
  <circle cx="545" cy="149" r="5" stroke="var(--accent)" opacity=".65"/>
  <ellipse cx="317" cy="274" rx="221" ry="23" fill="var(--shadow-strong)"/>

  <g class="login-art-raised" stroke-linecap="round" stroke-linejoin="round">
    <path d="M148 140c56-24 118-21 166 7 51-28 114-32 164-12l24 113c-70-14-132-4-188 26-61-28-120-35-186-21z" fill="url(#login-art-accent)"/>
    <path d="M149 135c57-23 113-20 165 9v119c-56-28-119-35-180-20z" fill="var(--surface-2)" stroke="var(--accent)" stroke-width="1.7"/>
    <path d="M314 144c52-29 112-32 163-12l18 108c-68-10-123-2-181 23z" fill="var(--accent-soft)" stroke="var(--accent)" stroke-width="1.7"/>
    <path d="M153 128c57-22 112-20 161 10v116c-55-29-113-35-172-19z" fill="url(#login-art-paper)" stroke="var(--accent)" stroke-width="1.6"/>
    <path d="M314 138c49-31 107-32 157-12l16 105c-65-9-117 1-173 23z" fill="var(--surface)" stroke="var(--accent)" stroke-width="1.6"/>
    <path d="M174 153c29-10 68-10 99 1m-105 17c33-9 74-5 109 7m-110 12c36-8 76-4 105 8m-108 10c25-5 46-5 67 0" stroke="var(--accent)" stroke-opacity=".53" stroke-width="2.1"/>
    <path d="M340 151c32-14 70-18 102-12l7 34c-36-4-72 2-108 15z" fill="var(--accent-soft)" stroke="var(--accent-line)" stroke-width="1.3"/>
    <path d="M353 163c26-8 48-11 74-9m-74 19c16-5 32-8 48-9m-59 40c29-12 60-16 89-15m-88 26c21-8 45-13 66-14" stroke="var(--accent)" stroke-opacity=".52" stroke-width="2"/>
    <path d="M398 118c6-1 13-1 20-1l4 40-11-6-10 9z" fill="url(#login-art-accent)"/>
    <path d="M314 148v92" stroke="var(--accent)" stroke-opacity=".57" stroke-width="1.5"/>
  </g>

  <g class="login-art-raised" transform="translate(54 54) rotate(-9 74 49)">
    <rect width="154" height="101" rx="13" fill="var(--surface)" stroke="var(--accent-line)" stroke-width="1.6"/>
    <rect x="10" y="10" width="134" height="63" rx="7" fill="var(--accent-soft)"/>
    <path d="M18 63c18-12 42-13 62-2 17-7 36-10 56-4" stroke="var(--accent-line)" stroke-width="1.4"/>
    <circle cx="77" cy="41" r="17" fill="url(#login-art-accent)"/>
    <path d="m73 33 13 8-13 8z" fill="var(--on-accent)"/>
    <path d="M14 87h126" stroke="var(--track)" stroke-width="3" stroke-linecap="round"/>
    <path d="M14 87h52" stroke="var(--accent)" stroke-width="3" stroke-linecap="round"/>
    <circle cx="66" cy="87" r="4" fill="var(--accent)"/>
  </g>

  <g class="login-art-raised" transform="translate(446 37) rotate(8 60 45)">
    <rect width="122" height="91" rx="12" fill="var(--surface)" stroke="var(--accent-line)" stroke-width="1.6"/>
    <rect x="12" y="13" width="24" height="24" rx="7" fill="url(#login-art-accent)"/>
    <path d="m18 25 4 4 8-9" stroke="var(--on-accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
    <path d="M47 21h55m-55 10h33m-33 20h53m-53 19h39" stroke="var(--accent)" stroke-opacity=".53" stroke-width="2.2" stroke-linecap="round"/>
    <circle cx="24" cy="51" r="5" stroke="var(--accent)" stroke-opacity=".60" stroke-width="1.5"/>
    <circle cx="24" cy="70" r="5" stroke="var(--accent)" stroke-opacity=".60" stroke-width="1.5"/>
  </g>

  <g class="login-art-raised" transform="translate(474 189) rotate(-6 52 37)">
    <rect width="108" height="73" rx="11" fill="var(--surface)" stroke="var(--accent-line)" stroke-width="1.5"/>
    <path d="M15 18v39h78M18 43h75M18 30h75" stroke="var(--line)" stroke-width="1.2"/>
    <path d="m24 48 18-13 13 5 24-17" stroke="var(--accent)" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>
    <circle cx="79" cy="23" r="4" fill="var(--accent-fill)"/>
  </g>
</svg>`;
