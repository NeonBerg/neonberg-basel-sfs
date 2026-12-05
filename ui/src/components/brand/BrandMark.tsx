/** NeonBerg brandmark: isometric cube (from the design concept). Decorative; label the surrounding element. */
export function BrandGlyph({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 36 36" className={className} aria-hidden="true" focusable="false">
      <path d="M18 4 30 11v14L18 32 6 25V11Z" fill="none" stroke="currentColor" strokeWidth="1.5" />
      <path
        d="M6 11 18 18l12-7M18 18v14M18 4v7m-7 4 7 4 7-4"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinejoin="round"
      />
      <path d="M18 4 24 7.5 18 11 12 7.5Z" fill="currentColor" opacity=".85" />
    </svg>
  );
}
