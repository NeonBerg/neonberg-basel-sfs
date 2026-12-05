import { Square, Timer } from "lucide-react";

export const LONG_WAIT_S = 15;

// Workshop copy rotates on the browser clock, independently of the request.
const PHRASE_SECONDS = 4.5;
const WAITING_PHRASES = [
  "Measuring twice…",
  "Turning the gears…",
  "Finding the right fit…",
  "Connecting the beams…",
  "Tightening the bolts…",
  "Putting the pieces together…",
  "Still on the job…",
  "Laying the groundwork…",
];

export function CubeOrbit({ size = 112 }: { size?: number }) {
  return (
    <svg className="nb-cube-orbit" width={size} height={size} viewBox="0 0 120 120" aria-hidden="true" focusable="false">
      <defs>
        <radialGradient id="nb-loader-glow">
          <stop stopColor="#f6b7bd" stopOpacity=".6" />
          <stop offset="1" stopColor="#f6b7bd" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="nb-loader-fill" x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="#fbe3e5" />
          <stop offset="1" stopColor="#fff" />
        </linearGradient>
      </defs>
      <circle className="nb-lo-glow" cx="60" cy="60" r="56" fill="url(#nb-loader-glow)" />
      {/* outer ring + particles, slow */}
      <g className="nb-lo-ring nb-lo-ring--outer">
        <circle cx="60" cy="60" r="50" fill="none" stroke="#d9c4c7" strokeWidth=".8" strokeDasharray="2.5 5" />
        <circle cx="60" cy="10" r="2.6" fill="#b42537" />
        <circle cx="103.3" cy="85" r="1.8" fill="#e30613" opacity=".8" />
        <circle cx="16.7" cy="85" r="1.4" fill="#b42537" opacity=".6" />
      </g>
      {/* inner ring + particles, faster and reversed */}
      <g className="nb-lo-ring nb-lo-ring--inner">
        <circle cx="60" cy="60" r="38" fill="none" stroke="#e4cfd2" strokeWidth=".8" />
        <circle cx="98" cy="60" r="2.2" fill="#e30613" />
        <circle cx="41" cy="27.1" r="1.5" fill="#b42537" opacity=".7" />
      </g>
      {/* cube */}
      <g className="nb-lo-cube">
        <path d="M60 36 79 47v22L60 80 41 69V47Z" fill="url(#nb-loader-fill)" stroke="#b42537" strokeWidth="1.2" />
        <path d="M60 36 79 47 60 58 41 47Z" fill="#f4d3d7" stroke="#b42537" strokeWidth="1.1" />
        <path d="M60 58v22L79 69V47Z" fill="#ecb2b9" stroke="#b42537" strokeWidth="1.1" />
        <path d="m60 41 10 6-10 6-10-6Z" fill="#e30613" opacity=".9" />
      </g>
    </svg>
  );
}

interface NeonLoaderProps {
  elapsed: number;
  onStop: () => void;
}

export function NeonLoader({ elapsed, onStop }: NeonLoaderProps) {
  const phraseIndex = Math.floor(elapsed / PHRASE_SECONDS) % WAITING_PHRASES.length;
  return (
    <section className="nb-loader" aria-label="Pending question">
      <div className="nb-loader-art">
        <CubeOrbit />
      </div>
      <div className="nb-loader-copy">
        <h2><span role="status">Waiting for a response</span></h2>
        <div className="nb-loader-phrases" aria-hidden="true">
          {WAITING_PHRASES.map((phrase, index) => (
            <span key={phrase} className="nb-loader-phrase" data-active={index === phraseIndex}>
              {phrase}
            </span>
          ))}
        </div>
      </div>
      <div className="nb-loader-controls">
        <span className="nb-loader-time" role="timer" aria-label={`${Math.floor(elapsed)} seconds elapsed`}>
          <Timer aria-hidden="true" size={14} />
          {elapsed.toFixed(1)} s
        </span>
        <span className="nb-loader-rule" aria-hidden="true" />
        <button type="button" className="nb-stop nb-stop--ghost" onClick={onStop} title="Stop waiting for this answer (Esc)">
          <Square aria-hidden="true" /> Stop request
        </button>
      </div>
      <div className="nb-loader-advisory" role="status">
        {elapsed >= LONG_WAIT_S && (
          <p className="nb-loader-note">
            Technical questions can take longer to answer. You can keep waiting or stop the request.
          </p>
        )}
      </div>
    </section>
  );
}
