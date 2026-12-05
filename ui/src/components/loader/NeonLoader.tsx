/**
 * Signature waiting state: the NeonBerg cube with two orbital rings, orbiting particles, a soft glow and an
 * indeterminate line. It reports only what the browser knows: that a request is open and for how long.
 * No stages, percentages or reasoning are shown (the API reports none while it works).
 */
import { Square } from "lucide-react";

/** After this many seconds, explain that technical questions can take longer. */
export const LONG_WAIT_S = 15;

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
  const long = elapsed >= LONG_WAIT_S;
  return (
    <section className="nb-loader" role="status" aria-live="polite" aria-label="Preparing your answer">
      <div className="nb-loader-art">
        <CubeOrbit />
      </div>
      <div className="nb-loader-body">
        <div className="nb-loader-head">
          <h2>Preparing your answer</h2>
          <span className="nb-loader-time" aria-label={`${Math.floor(elapsed)} seconds elapsed`}>
            {elapsed.toFixed(1)} s
          </span>
        </div>
        <p className="nb-loader-sub">Working on your technical question.</p>
        <div className="nb-loader-line" aria-hidden="true">
          <span />
        </div>
        {long && (
          <p className="nb-loader-note">
            Technical questions can take longer to answer. You can keep waiting or stop the request.
          </p>
        )}
        <button type="button" className="nb-stop nb-stop--ghost" onClick={onStop} title="Stop waiting for this answer (Esc)">
          <Square aria-hidden="true" /> Stop request
        </button>
      </div>
    </section>
  );
}
