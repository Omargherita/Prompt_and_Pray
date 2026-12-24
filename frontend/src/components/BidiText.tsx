import type { ReactNode } from "react";
export function Bidi({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <bdi className={className} dir="ltr">
      {children}
    </bdi>
  );
}
