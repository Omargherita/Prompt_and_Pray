import React from "react";

/**
 * Isolates LTR tokens (course codes, credit/time ranges, GPAs, filenames)
 * so they never scramble inside Arabic RTL sentences.
 */
export function Bidi({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <bdi dir="ltr" className={`inline-block font-mono tabular-nums ${className}`}>
      {children}
    </bdi>
  );
}
