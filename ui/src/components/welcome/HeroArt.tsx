/**
 * Engineering-inspired hero illustration from the design concept: isometric cube, measurement grid,
 * dimension rings and orbiting points. Animation is CSS (neonberg.css) and stops under prefers-reduced-motion.
 */
export function HeroArt() {
  return (
    <svg
      className="nb-hero-art"
      viewBox="0 0 430 280"
      role="img"
      aria-label="Abstract engineering illustration: a product cube inside measurement rings"
    >
      <defs>
        <linearGradient id="nb-artfill" x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="#fbf0e8" />
          <stop offset="1" stopColor="#fff" />
        </linearGradient>
        <linearGradient id="nb-art-side" x2="1" y2="1">
          <stop stopColor="#b77775" />
          <stop offset="1" stopColor="#6f3c42" />
        </linearGradient>
        <radialGradient id="nb-glow">
          <stop stopColor="#ff746e" stopOpacity=".25" />
          <stop offset="1" stopColor="#ff746e" stopOpacity="0" />
        </radialGradient>
      </defs>
      <circle className="nb-glow" cx="215" cy="135" r="125" fill="url(#nb-glow)" />
      <g fill="none" stroke="#d1b6b3" opacity=".52" strokeWidth=".8">
        <circle cx="215" cy="135" r="110" strokeDasharray="3 6" />
        <circle cx="215" cy="135" r="83" />
        <circle cx="215" cy="135" r="64" strokeDasharray="2 4" />
        <path d="M52 135h326M215 8v254" strokeDasharray="3 6" />
      </g>
      <g className="nb-orbit" fill="#ffb0a0">
        <circle cx="215" cy="25" r="4" />
        <circle cx="325" cy="135" r="4" />
        <circle cx="160" cy="230" r="3" />
      </g>
      <g className="nb-orbit nb-orbit--reverse" fill="#ff726c" opacity=".75">
        <circle cx="298" cy="194" r="2.5" />
        <circle cx="132" cy="76" r="2.5" />
      </g>
      <g className="nb-float">
        <path d="M215 53 286 94v82l-71 41-71-41V94Z" fill="url(#nb-artfill)" stroke="#b42537" strokeWidth="1.5" />
        <path d="M215 53 286 94l-71 41-71-41Z" fill="#f7e6db" stroke="#b42537" strokeWidth="1.3" />
        <path d="M215 135v82l-71-41V94Z" fill="url(#nb-artfill)" stroke="#b42537" strokeWidth="1.3" />
        <path d="M215 135v82l71-41V94Z" fill="url(#nb-art-side)" stroke="#d5a8a4" strokeWidth="1.3" />
        <path d="m215 71 39 23-39 23-39-23Z" fill="#e30613" opacity=".9" />
        <path d="M156 119l46 27m-46-14 46 27m-46-14 46 27m-46-14 46 27" stroke="#b42537" opacity=".45" fill="none" />
        <path d="m227 148 47-27m-47 40 47-27m-47 40 47-27m-47 40 47-27" stroke="#f2cfbf" opacity=".55" fill="none" />
      </g>
      <g fontFamily="Inter Variable, sans-serif" fontSize="8" fontWeight="600" fill="#e4cfca" letterSpacing="1.4">
        <text x="22" y="42">KNOWLEDGE</text>
        <text x="314" y="225">EVIDENCE</text>
        <path d="M76 46h48l30 27M303 183l25 35h38" fill="none" stroke="#cbb0a9" strokeWidth=".8" />
      </g>
    </svg>
  );
}
