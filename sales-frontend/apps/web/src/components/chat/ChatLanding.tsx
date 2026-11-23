"use client";

import { Suspense, forwardRef } from "react";

import { IntegrationConnectedCue } from "@/components/integrations/IntegrationConnectedCue";
import { MainContent } from "@/components/layout";
import {
  IntegrationBanner,
  Logo,
  MainInput,
  PromptCards,
} from "@/components/sales-assistant";
import type { MainInputHandle } from "@/components/sales-assistant";

export interface ChatLandingProps {
  onSubmit: (query: string) => void | Promise<void>;
  onFileUpload: (files: File[]) => void;
  onPromptSelect: (text: string) => void;
  shuffleKey: number;
}

export const ChatLanding = forwardRef<MainInputHandle, ChatLandingProps>(
  function ChatLanding(
    { onSubmit, onFileUpload, onPromptSelect, shuffleKey },
    ref
  ) {
    return (
      <MainContent className="pt-16 md:pt-12 lg:pt-16">
        <header className="mb-0 flex flex-col items-center">
          <div className="relative inline-flex items-center justify-center">
            <Logo />
            <Suspense fallback={null}>
              <IntegrationConnectedCue />
            </Suspense>
          </div>
        </header>

        <div className="chat-input-container-wrapper -mt-16 mb-6">
          <MainInput
            ref={ref}
            onSubmit={onSubmit}
            onFileUpload={onFileUpload}
            placeholder="Ask Clonett about your sales..."
          />
        </div>

        <div className="mb-8">
          <IntegrationBanner />
        </div>

        <div className="mb-12">
          <PromptCards
            onPromptSelect={onPromptSelect}
            shuffleKey={shuffleKey}
          />
        </div>
      </MainContent>
    );
  }
);
