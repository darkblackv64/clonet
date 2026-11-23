"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

interface SidebarContextType {
  isExpanded: boolean;
  isMobile: boolean;
  isTablet: boolean;
  toggleSidebar: () => void;
  closeSidebar: () => void;
  /**
   * Bumps on every call; the Sidebar's own data-fetch effect depends on this
   * instead of the current pathname (which changed on every navigation and
   * caused redundant refetches). Any component that mutates something the
   * sidebar displays (a new chat, a lead converting to a deal, a
   * confirmation being resolved) calls this instead of relying on an
   * incidental route change.
   */
  refreshToken: number;
  refreshSidebarData: () => void;
}

const SidebarContext = createContext<SidebarContextType | null>(null);

const SIDEBAR_STORAGE_KEY = "sidebarExpanded";
const DESKTOP_BREAKPOINT = 1200;
const TABLET_BREAKPOINT = 768;

export function SidebarProvider({ children }: { children: ReactNode }) {
  const [isExpanded, setIsExpanded] = useState(false);
  const [isMobile, setIsMobile] = useState(false);
  const [isTablet, setIsTablet] = useState(false);
  const [refreshToken, setRefreshToken] = useState(0);

  const refreshSidebarData = useCallback(() => {
    setRefreshToken((token) => token + 1);
  }, []);

  useEffect(() => {
    const handleResize = () => {
      const width = window.innerWidth;
      const mobile = width < TABLET_BREAKPOINT;
      const tablet = width >= TABLET_BREAKPOINT && width < DESKTOP_BREAKPOINT;
      
      setIsMobile(mobile);
      setIsTablet(tablet);

      if (width >= DESKTOP_BREAKPOINT) {
        const savedState = localStorage.getItem(SIDEBAR_STORAGE_KEY);
        // First visit (nothing saved yet): start open, so Team and Team overview
        // are visible. Afterwards respect whatever the person chose.
        setIsExpanded(savedState === null ? true : savedState === "true");
      } else {
        setIsExpanded(false);
      }
    };

    handleResize();

    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  const toggleSidebar = useCallback(() => {
    setIsExpanded((prev) => {
      const newState = !prev;
      // Save state only on desktop
      if (window.innerWidth >= DESKTOP_BREAKPOINT) {
        localStorage.setItem(SIDEBAR_STORAGE_KEY, String(newState));
      }
      return newState;
    });
  }, []);

  const closeSidebar = useCallback(() => {
    setIsExpanded(false);
  }, []);

  return (
    <SidebarContext.Provider
      value={{
        isExpanded,
        isMobile,
        isTablet,
        toggleSidebar,
        closeSidebar,
        refreshToken,
        refreshSidebarData,
      }}
    >
      {children}
    </SidebarContext.Provider>
  );
}

export function useSidebar() {
  const context = useContext(SidebarContext);
  if (!context) {
    throw new Error("useSidebar must be used within a SidebarProvider");
  }
  return context;
}


