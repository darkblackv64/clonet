"use client";

import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
  type KeyboardEvent,
  type ChangeEvent,
} from "react";

import { ArrowUp, Mic, Plus } from "lucide-react";

import { cn } from "@/lib/utils";

interface MainInputProps {
  onSubmit: (query: string) => void;
  onFileUpload?: (files: File[]) => void;
  placeholder?: string;
}

export interface MainInputHandle {
  setValue: (value: string) => void;
  focus: () => void;
}

export const MainInput = forwardRef<MainInputHandle, MainInputProps>(
  function MainInput(
    {
      onSubmit,
      onFileUpload,
      placeholder = "Ask Clonett about your sales...",
    },
    ref
  ) {
    const [value, setValue] = useState("");
    const [isFocused, setIsFocused] = useState(false);
    const [isRecording, setIsRecording] = useState(false);
    const [isTranscribing, setIsTranscribing] = useState(false);
    const textareaRef = useRef<HTMLTextAreaElement>(null);
    const fileInputRef = useRef<HTMLInputElement>(null);
    const mediaRecorderRef = useRef<MediaRecorder | null>(null);
    const audioChunksRef = useRef<Blob[]>([]);

    useEffect(() => {
      if (textareaRef.current && value) {
        requestAnimationFrame(() => {
          if (textareaRef.current) {
            textareaRef.current.scrollTop = 0;
          }
        });
      }
    }, [value]);

    useImperativeHandle(ref, () => ({
      setValue: (newValue: string) => {
        setValue(newValue);
      },
      focus: () => {
        textareaRef.current?.focus();
      },
    }));

    const handleSubmit = () => {
      if (value.trim()) {
        onSubmit(value.trim());
        setValue("");
      }
    };

    const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        handleSubmit();
      }
    };

    const handleTextareaChange = (e: ChangeEvent<HTMLTextAreaElement>) => {
      setValue(e.target.value);
    };

    const handleUploadClick = () => {
      fileInputRef.current?.click();
    };

    const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
      const files = Array.from(e.target.files || []);
      if (files.length > 0) {
        onFileUpload?.(files);
      }
      e.target.value = "";
    };

    const stopRecording = () => {
      if (mediaRecorderRef.current) {
        mediaRecorderRef.current.stop();
      }
      setIsRecording(false);
    };

    const handleToggleRecording = async () => {
      if (isRecording) {
        stopRecording();
        return;
      }
      if (!navigator.mediaDevices?.getUserMedia) {
        return;
      }
      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch {
        window.alert(
          "Error accessing microphone. Please check permissions and try again."
        );
        return;
      }

      const mediaRecorder = new MediaRecorder(stream, { mimeType: "audio/webm" });
      audioChunksRef.current = [];
      mediaRecorderRef.current = mediaRecorder;
      mediaRecorder.ondataavailable = (event: BlobEvent) => {
        if (event.data.size > 0) {
          audioChunksRef.current.push(event.data);
        }
      };

      mediaRecorder.onstop = async () => {
        stream.getTracks().forEach((track) => track.stop());

        const blob = new Blob(audioChunksRef.current, { type: "audio/webm" });
        if (blob.size === 0) {
          return;
        }

        setIsTranscribing(true);
        try {
          const formData = new FormData();
          formData.append("file", blob, "recording.webm");

          const apiUrl =
            process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

          const response = await fetch(
            `${apiUrl}/api/v1/voice/speech-to-text`,
            {
              method: "POST",
              body: formData,
            }
          );

          if (!response.ok) {
            window.alert("Error transcribing audio. Please try again.");
            return;
          }

          const data = (await response.json()) as { text?: string };
          if (data.text) {
            const currentValue = textareaRef.current?.value ?? value;
            const message = currentValue
              ? `${currentValue} ${data.text}`
              : data.text;

            if (message.trim()) {
              onSubmit(message.trim());
              setValue("");
            }
          }
        } catch {
          window.alert("Error calling speech-to-text service. Please try again.");
        } finally {
          setIsTranscribing(false);
        }
      };
      mediaRecorder.start();
      setIsRecording(true);
    };

    const isVoiceBusy = isRecording || isTranscribing;

    return (
      <div
        className={cn(
          "chat-input-container",
          "relative flex flex-col rounded-xl px-4 pt-3 pb-1",
          "bg-[var(--bg-secondary)] border transition-all duration-200",
          isFocused
            ? "border-[var(--accent-primary)] ring-2 ring-[var(--accent-primary)]/30"
            : "border-[var(--border-input)]"
        )}
      >
        {/* Textarea - Full width */}
        <textarea
          ref={textareaRef}
          value={value}
          onChange={handleTextareaChange}
          onFocus={() => setIsFocused(true)}
          onBlur={() => setIsFocused(false)}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          rows={1}
          className={cn(
            "w-full bg-transparent outline-none resize-none",
            "text-[14px] md:text-[15px] leading-relaxed",
            "py-2 h-[80px] overflow-y-scroll",
            "text-[var(--text-primary)] placeholder:text-[var(--text-tertiary)]",
            "whitespace-pre-wrap",
            "[&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-thumb]:bg-[var(--bg-tertiary)] [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:border-2 [&::-webkit-scrollbar-thumb]:border-transparent [&::-webkit-scrollbar-thumb]:bg-clip-padding",
            "[&::-webkit-scrollbar-track]:bg-transparent"
          )}
          aria-label="Chat input"
        />

        {/* Hidden file input */}
        <input
          ref={fileInputRef}
          type="file"
          accept="image/*,.pdf,.doc,.docx,.txt"
          multiple
          onChange={handleFileChange}
          className="hidden"
        />

        {/* Buttons row - Below textarea */}
        <div className="flex items-center justify-between gap-3 mt-auto pt-0">
          {/* Left side buttons */}
          <div className="flex items-center gap-2">
            {/* Upload button */}
            <button
              type="button"
              onClick={handleUploadClick}
              className={cn(
                "chat-button flex-shrink-0",
                "flex items-center justify-center",
                "size-8 md:size-8 rounded-lg",
                "bg-transparent border border-[var(--border-default)]",
                "text-[var(--text-secondary)]",
                "transition-smooth",
                "hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] hover:border-[var(--border-hover)]"
              )}
              aria-label="Upload files"
              title="Upload files (images, PDFs, documents)"
            >
              <Plus className="size-3.5" />
            </button>

            {/* Voice input button */}
            <button
              type="button"
              onClick={handleToggleRecording}
              disabled={isTranscribing}
              className={cn(
                "chat-button flex-shrink-0",
                "inline-flex items-center justify-center gap-1.5",
                "h-9 md:h-9 px-3 rounded-full",
                "border text-xs font-medium",
                isVoiceBusy
                  ? "bg-[var(--accent-primary)] text-white border-[var(--accent-primary)] shadow-sm animate-pulse"
                  : "bg-[var(--bg-tertiary)] border-[var(--accent-primary)] text-[var(--accent-primary)] hover:bg-[var(--accent-primary)] hover:text-white hover:border-[var(--accent-primary)] shadow-sm",
                "transition-smooth"
              )}
              aria-label={
                isRecording ? "Stop microphone" : "Talk to the assistant"
              }
            >
              <Mic className="size-4" />
              <span className="hidden md:inline">Voice</span>
            </button>
          </div>

          <div className="flex items-center gap-3 flex-shrink-0">
            {/* Submit button */}
            <button
              type="button"
              onClick={handleSubmit}
              disabled={!value.trim()}
              className={cn(
                "chat-button-submit flex items-center justify-center",
                "size-8 md:size-8 rounded-lg",
                "border-none transition-smooth",
                value.trim()
                  ? "bg-[var(--accent-primary)] text-white hover:bg-[var(--accent-hover)] active:bg-[var(--accent-active)] active:scale-95"
                  : "bg-[var(--bg-tertiary)] text-[var(--text-tertiary)] cursor-not-allowed"
              )}
              aria-label="Send message"
            >
              <ArrowUp className="size-3.5" />
            </button>
          </div>
        </div>
      </div>
    );
  }
);
