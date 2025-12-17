"""Session discovery and hierarchy building."""

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Session:
    """Session metadata."""

    id: str
    project_slug: str
    timestamp: str
    parent_id: str | None
    children: list["Session"]
    events_path: Path
    transcript_path: Path
    metadata: dict


@dataclass
class Project:
    """Project metadata."""

    slug: str
    path: Path
    sessions: list[Session]


@dataclass
class SessionTree:
    """Complete session tree."""

    projects: list[Project]
    session_index: dict[str, Session]


def _is_flat_layout(sessions_dir: Path) -> bool:
    """Detect if directory uses flat layout (sessions directly in dir) vs hierarchical."""
    # Flat layout indicators: index.json exists, or no "projects" subdirectory
    if (sessions_dir / "index.json").exists():
        return True
    # Check if children are session dirs (contain session.json) vs project dirs
    for child in sessions_dir.iterdir():
        if child.is_dir():
            if (child / "session.json").exists():
                return True
            if (child / "sessions").is_dir():
                return False
    return False


def _scan_flat_sessions(sessions_dir: Path) -> SessionTree:
    """Scan flat layout where sessions are directly in the directory."""
    projects_map: dict[str, list[Session]] = {}
    session_index = {}

    for session_dir in sessions_dir.iterdir():
        if not session_dir.is_dir():
            continue

        session_id = session_dir.name
        metadata_path = session_dir / "session.json"
        events_path = session_dir / "events.jsonl"
        transcript_path = session_dir / "transcript.jsonl"

        # Parse metadata
        metadata = {}
        parent_id = None
        timestamp = ""
        project_slug = "default"

        if metadata_path.exists():
            try:
                with open(metadata_path, encoding="utf-8") as f:
                    metadata = json.load(f)
                    parent_id = metadata.get("parent_session_id")
                    # Support both field names
                    timestamp = metadata.get("created_at") or metadata.get("created", "")
                    # Use amplified_dir as project grouping
                    project_slug = metadata.get("amplified_dir", "default")
            except (json.JSONDecodeError, OSError):
                pass

        session = Session(
            id=session_id,
            project_slug=project_slug,
            timestamp=timestamp,
            parent_id=parent_id,
            children=[],
            events_path=events_path,
            transcript_path=transcript_path,
            metadata=metadata,
        )

        if project_slug not in projects_map:
            projects_map[project_slug] = []
        projects_map[project_slug].append(session)
        session_index[session_id] = session

    # Build projects list
    projects = []
    for slug, sessions in sorted(projects_map.items()):
        sessions.sort(key=lambda s: s.id)
        project = Project(
            slug=slug,
            path=sessions_dir,
            sessions=sessions,
        )
        projects.append(project)

    # Build parent-child relationships
    for session in session_index.values():
        if session.parent_id and session.parent_id in session_index:
            parent = session_index[session.parent_id]
            parent.children.append(session)

    return SessionTree(projects=projects, session_index=session_index)


def _scan_hierarchical_sessions(projects_dir: Path) -> SessionTree:
    """Scan hierarchical layout: projects/<slug>/sessions/<id>/."""
    projects = []
    session_index = {}

    for project_dir in sorted(projects_dir.iterdir()):
        if not project_dir.is_dir():
            continue

        project_slug = project_dir.name
        sessions_dir = project_dir / "sessions"

        if not sessions_dir.exists():
            continue

        project_sessions = []
        for session_dir in sessions_dir.iterdir():
            if not session_dir.is_dir():
                continue

            session_id = session_dir.name
            metadata_path = session_dir / "metadata.json"
            events_path = session_dir / "events.jsonl"
            transcript_path = session_dir / "transcript.jsonl"

            metadata = {}
            parent_id = None
            timestamp = ""

            if metadata_path.exists():
                try:
                    with open(metadata_path, encoding="utf-8") as f:
                        metadata = json.load(f)
                        parent_id = metadata.get("parent_session_id")
                        timestamp = metadata.get("created", "")
                except (json.JSONDecodeError, OSError):
                    pass

            session = Session(
                id=session_id,
                project_slug=project_slug,
                timestamp=timestamp,
                parent_id=parent_id,
                children=[],
                events_path=events_path,
                transcript_path=transcript_path,
                metadata=metadata,
            )

            project_sessions.append(session)
            session_index[session_id] = session

        project_sessions.sort(key=lambda s: s.id)

        project = Project(
            slug=project_slug,
            path=project_dir,
            sessions=project_sessions,
        )
        projects.append(project)

    # Build parent-child relationships
    for session in session_index.values():
        if session.parent_id and session.parent_id in session_index:
            parent = session_index[session.parent_id]
            parent.children.append(session)

    return SessionTree(projects=projects, session_index=session_index)


def scan_projects(sessions_dir: Path | None = None) -> SessionTree:
    """
    Scan sessions directory and build session tree.

    Automatically detects layout:
    - Flat: sessions directly in directory (e.g., ~/.amplifierd/state/sessions/)
    - Hierarchical: projects/<slug>/sessions/<id>/ (e.g., ~/.amplifier/projects/)

    Args:
        sessions_dir: Path to sessions directory. Defaults to ~/.amplifier/projects
                      for backwards compatibility.

    Returns:
        SessionTree with all projects and sessions (empty if dir doesn't exist)
    """
    if sessions_dir is None:
        sessions_dir = Path.home() / ".amplifier" / "projects"

    if not sessions_dir.exists():
        return SessionTree(projects=[], session_index={})

    if _is_flat_layout(sessions_dir):
        return _scan_flat_sessions(sessions_dir)
    else:
        return _scan_hierarchical_sessions(sessions_dir)


def get_session(session_id: str, tree: SessionTree) -> Session | None:
    """Fast lookup via session_index."""
    return tree.session_index.get(session_id)


def get_session_hierarchy(session_id: str, tree: SessionTree) -> list[Session]:
    """
    Get session ancestry: [root, ..., parent, session].

    Used for breadcrumb navigation.

    Args:
        session_id: Session UUID
        tree: SessionTree

    Returns:
        List of sessions from root to target session
    """
    session = get_session(session_id, tree)
    if not session:
        return []

    hierarchy = [session]

    # Walk up to root
    current = session
    while current.parent_id:
        parent = get_session(current.parent_id, tree)
        if not parent:
            break
        hierarchy.insert(0, parent)
        current = parent

    return hierarchy
