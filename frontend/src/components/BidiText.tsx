import type { ReactNode } from "react";
export function Bidi({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <bdi className={`ltr-code ${className}`.trim()} dir="ltr">
      {children}
    </bdi>
  );
}
