// The signature visual: two interlocking rings representing the
// teacher -> student -> teacher feedback loop that gives the product its name.
export default function LoopMark({ size = 26 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <circle cx="13" cy="16" r="8.5" stroke="#1f4b40" strokeWidth="2.6" />
      <circle cx="20" cy="12" r="6" stroke="#e8a33d" strokeWidth="2.6" />
    </svg>
  );
}
