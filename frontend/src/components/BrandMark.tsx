/** Il segno del prodotto: un foglio con l'angolo piegato e il richiamo di una citazione. */
export function BrandMark({ size = 22 }: { size?: number }) {
  return (
    <svg
      className="brand-mark"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M5 2.75h9.5L19 7.25V21.25H5z" />
      <path d="M14.5 2.75v4.5H19" />
      <path d="M8.5 11.5h7M8.5 14.5h4.5" strokeLinecap="round" />
      <rect x="13.25" y="15.75" width="5.25" height="5.25" rx="1" fill="#1d5fbf" stroke="none" />
    </svg>
  );
}
