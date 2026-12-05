import { HeroArt } from "./HeroArt";

export function Hero() {
  return (
    <section className="nb-hero" aria-labelledby="nb-hero-title">
      <div className="nb-hero-beams" aria-hidden="true" />
      <div className="nb-hero-copy">
        <div className="nb-eyebrow">Evidence-first AI workspace</div>
        <h1 id="nb-hero-title">
          Technical knowledge,
          <br />
          <em>without the guesswork.</em>
        </h1>
        <p>
          Ask about SFS product specifications, applications and documentation in German, English, French or
          Italian. Explore document-grounded answers with traceable sources.
        </p>
      </div>
      <HeroArt />
    </section>
  );
}
