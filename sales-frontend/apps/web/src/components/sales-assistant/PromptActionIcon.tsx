"use client";

import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  BarChart3,
  Calendar,
  CheckCircle,
  CheckSquare,
  Database,
  Edit,
  Eye,
  FileCheck,
  FileText,
  HelpCircle,
  List,
  Lock,
  Mail,
  MessageSquare,
  Phone,
  RefreshCw,
  Search,
  Shield,
  Target,
  Trophy,
  User,
  UserX,
  Users,
} from "lucide-react";

interface PromptActionIconProps {
  name: string;
  size?: number;
  className?: string;
}

export function PromptActionIcon({ name, size = 18, className = "" }: PromptActionIconProps) {
  const iconProps = {
    style: { width: size, height: size },
    className: `text-[var(--text-secondary)] ${className}`,
  };

  switch (name) {
    case "chart":
    case "graph":
      return <BarChart3 {...iconProps} />;
    
    case "calendar":
      return <Calendar {...iconProps} />;
    
    case "contact":
    case "user":
      return <User {...iconProps} />;
    
    case "phone":
    case "dialer":
      return <Phone {...iconProps} />;
    
    case "target":
      return <Target {...iconProps} />;
    
    case "trophy":
      return <Trophy {...iconProps} />;
    
    case "checklist":
    case "tasks":
      return <CheckSquare {...iconProps} />;
    
    case "alert-circle":
      return <AlertCircle {...iconProps} />;
    
    case "refresh":
    case "refresh-cw":
      return <RefreshCw {...iconProps} />;
    
    case "users":
      return <Users {...iconProps} />;
    
    case "file-text":
      return <FileText {...iconProps} />;
    
    case "arrow-right":
      return <ArrowRight {...iconProps} />;
    
    case "mail":
    case "email":
      return <Mail {...iconProps} />;
    
    case "message-square":
    case "message":
      return <MessageSquare {...iconProps} />;
    
    case "database":
      return <Database {...iconProps} />;
    
    case "edit":
      return <Edit {...iconProps} />;
    
    case "check-circle":
      return <CheckCircle {...iconProps} />;
    
    case "alert-triangle":
    case "warning":
      return <AlertTriangle {...iconProps} />;
    
    case "shield":
      return <Shield {...iconProps} />;
    
    case "eye":
      return <Eye {...iconProps} />;
    
    case "file-check":
      return <FileCheck {...iconProps} />;
    
    case "search":
      return <Search {...iconProps} />;
    
    case "list":
      return <List {...iconProps} />;
    
    case "user-x":
      return <UserX {...iconProps} />;
    
    case "lock":
      return <Lock {...iconProps} />;
    
    case "help-circle":
      return <HelpCircle {...iconProps} />;
    
    default:
      return <BarChart3 {...iconProps} />;
  }
}


