# Diagrams

## Module map

Finch is a terminal agent harness for small local models with streamed markdown, tool calls, and permission prompts, organized into modules covering agent logic, CLI entry, config, UI, LLM backends, tools, scheduling, and more.

```mermaid
graph LR
  m_finch___init__["finch.__init__"]
  m_finch___main__["finch.__main__"]
  m_finch_agent["finch.agent"]
  m_finch_cli["finch.cli"]
  m_finch_config["finch.config"]
  m_finch_docs["finch.docs"]
  m_finch_heuristics["finch.heuristics"]
  m_finch_llm["finch.llm"]
  m_finch_mcp["finch.mcp"]
  m_finch_osutil["finch.osutil"]
  m_finch_safety["finch.safety"]
  m_finch_scheduler["finch.scheduler"]
  m_finch_settings_menu["finch.settings_menu"]
  m_finch_souls["finch.souls"]
  m_finch_themes["finch.themes"]
  m_finch_tools["finch.tools"]
  m_finch_tricks["finch.tricks"]
  m_finch_ui["finch.ui"]
  m_scripts_pty_drive["scripts.pty_drive"]
  m_finch___main__ --> m_finch_cli
  m_finch_agent --> m_finch_config
  m_finch_agent --> m_finch_heuristics
  m_finch_agent --> m_finch_llm
  m_finch_agent --> m_finch_osutil
  m_finch_agent --> m_finch_souls
  m_finch_agent --> m_finch_tools
  m_finch_cli --> m_finch_agent
  m_finch_cli --> m_finch_config
  m_finch_cli --> m_finch_heuristics
  m_finch_cli --> m_finch_llm
  m_finch_cli --> m_finch_mcp
  m_finch_cli --> m_finch_osutil
  m_finch_cli --> m_finch_safety
  m_finch_cli --> m_finch_scheduler
  m_finch_cli --> m_finch_settings_menu
  m_finch_cli --> m_finch_souls
  m_finch_cli --> m_finch_themes
  m_finch_cli --> m_finch_tools
  m_finch_cli --> m_finch_tricks
  m_finch_cli --> m_finch_ui
  m_finch_config --> m_finch_osutil
  m_finch_config --> m_finch_tricks
  m_finch_heuristics --> m_finch_osutil
  m_finch_mcp --> m_finch_config
  m_finch_mcp --> m_finch_osutil
  m_finch_scheduler --> m_finch_config
  m_finch_scheduler --> m_finch_osutil
  m_finch_settings_menu --> m_finch_agent
  m_finch_settings_menu --> m_finch_config
  m_finch_settings_menu --> m_finch_osutil
  m_finch_settings_menu --> m_finch_scheduler
  m_finch_settings_menu --> m_finch_souls
  m_finch_settings_menu --> m_finch_themes
  m_finch_settings_menu --> m_finch_tools
  m_finch_settings_menu --> m_finch_tricks
  m_finch_souls --> m_finch_config
  m_finch_souls --> m_finch_osutil
  m_finch_tools --> m_finch_config
  m_finch_tools --> m_finch_docs
  m_finch_tools --> m_finch_llm
  m_finch_tools --> m_finch_osutil
  m_finch_tools --> m_finch_safety
  m_finch_ui --> m_finch_themes
```

## Classes

Agent runs the agent loop with UI and tools; App is the CLI orchestrator; ToolBox manages tool execution; OllamaBackend and OpenAIBackend provide LLM inference; TerminalUI extends PlainUI for terminal rendering; SettingsMenu configures items; EditConvergenceGuard, Looping, and RepeatWatch handle heuristic control.

`A <|-- B`: B inherits A. `A --> B`: A uses B.

```mermaid
classDiagram
  namespace finch_agent {
    class Agent
    class NullUI
    class Session
    class SubUI
  }
  namespace finch_cli {
    class App
  }
  namespace finch_config {
    class Settings
  }
  namespace finch_docs {
    class DocError
  }
  namespace finch_heuristics {
    class EditConvergenceGuard
    class Looping
    class RepeatWatch
  }
  namespace finch_llm {
    class Cancelled
    class InlineThinkSplitter
    class LLMError
    class OllamaBackend
    class OpenAIBackend
  }
  namespace finch_mcp {
    class MCPManager
    class StdioServer
  }
  namespace finch_safety {
    class Gate
  }
  namespace finch_scheduler {
    class Cron
  }
  namespace finch_settings_menu {
    class Item
    class SettingsMenu
  }
  namespace finch_tools {
    class Rollback
    class ToolBox
  }
  namespace finch_ui {
    class PlainUI
    class TerminalUI
  }
  namespace scripts_pty_drive {
    class TermScreen
  }
  Agent --> Cancelled
  Agent --> EditConvergenceGuard
  Agent --> LLMError
  Agent --> Looping
  Agent --> NullUI
  Agent --> RepeatWatch
  Agent --> Session
  Agent --> SubUI
  Agent --> ToolBox
  App --> Agent
  App --> Gate
  App --> MCPManager
  App --> PlainUI
  App --> Session
  App --> SettingsMenu
  App --> TerminalUI
  App --> ToolBox
  MCPManager --> StdioServer
  OllamaBackend --> Cancelled
  OllamaBackend --> InlineThinkSplitter
  OllamaBackend --> LLMError
  OpenAIBackend --> Cancelled
  OpenAIBackend --> InlineThinkSplitter
  OpenAIBackend --> LLMError
  RepeatWatch --> Looping
  SettingsMenu --> Item
  TerminalUI <|-- PlainUI
  ToolBox --> Cancelled
  ToolBox --> DocError
  ToolBox --> Rollback
```
