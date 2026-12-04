/** 品牌标：对话气泡 + 三条引文线 + 小圆点（推荐款 A，知识气泡） */

export function BrandMark({
  variant = "white",
  size = 30,
  className = "",
}: {
  variant?: "white" | "red";
  size?: number;
  className?: string;
}) {
  const tile = variant === "white" ? "#fff" : "#C8102E";
  const bubble = variant === "white" ? "#C8102E" : "#fff";
  const lines = variant === "white" ? "#fff" : "#C8102E";
  return (
    <svg
      viewBox="0 0 64 64"
      width={size}
      height={size}
      className={className}
      style={{ borderRadius: 8 }}
      aria-hidden
    >
      <rect width="64" height="64" rx="15" fill={tile} />
      <path
        d="M20 15h24a6 6 0 0 1 6 6v14a6 6 0 0 1-6 6H30l-7 8v-8h-3a6 6 0 0 1-6-6V21a6 6 0 0 1 6-6z"
        fill={bubble}
      />
      <path
        d="M23 25h18M23 33h11"
        stroke={lines}
        strokeWidth={3.4}
        strokeLinecap="round"
      />
      {variant === "white" && <circle cx="43" cy="38" r="2.6" fill="#C7D2FE" />}
    </svg>
  );
}
