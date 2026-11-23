"use client";

import Image from "next/image";

interface LogoProps {
  className?: string;
}

export function Logo({ className = "" }: LogoProps) {
  return (
    <div className={`logo-container text-center mb-10 md:mb-10 lg:mb-12 ${className}`}>
      <Image
        src="/clonet_black.jpg"
        alt="Clonett Sales AI Assistant - Your sales automation platform"
        width={400}
        height={160}
        className="logo mx-auto object-contain h-[120px] md:h-[150px] lg:h-[180px] w-auto max-w-[90%] -translate-y-8"
        priority
        fetchPriority="high"
      />
    </div>
  );
}
