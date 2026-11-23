"use client";

import Image from "next/image";

export function LoginBrand() {
  return (
    <div className="login-brand flex flex-col items-start text-left">
      <Image
        src="/clonet_black.jpg"
        alt="Clonett"
        width={400}
        height={160}
        className="h-28 w-auto object-contain sm:h-36 lg:h-44"
        priority
      />
      <h1 className="mt-6 text-6xl font-semibold leading-[0.9] tracking-tight text-[var(--text-primary)] sm:text-7xl lg:text-[6.5rem]">
        Clonett
      </h1>
      <p className="mt-5 max-w-md text-base leading-relaxed text-[var(--text-secondary)] sm:text-lg">
        The sales OS for deals, follow-ups, and deep research — in one flow.
      </p>
      <div className="mt-8 h-1.5 w-20 rounded-sm bg-[var(--accent-primary)]" />
    </div>
  );
}
