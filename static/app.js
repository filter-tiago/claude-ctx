/**
 * Claude Code Context Manager - Frontend Application
 */

// API base URL
const API_BASE = '';

// State
let currentSessionId = null;
let currentSessionProject = null;
let projects = [];
let cachedPatterns = {}; // Cache analysis results by session ID

// DOM Elements
const elements = {
    totalSessions: document.getElementById('total-sessions'),
    totalMessages: document.getElementById('total-messages'),
    totalTokens: document.getElementById('total-tokens'),
    activeProjects: document.getElementById('active-projects'),
    searchInput: document.getElementById('search-input'),
    projectFilter: document.getElementById('project-filter'),
    refreshBtn: document.getElementById('refresh-btn'),
    sessionsList: document.getElementById('sessions-list'),
    modal: document.getElementById('session-modal'),
    modalTitle: document.getElementById('modal-title'),
    modalMeta: document.getElementById('modal-meta'),
    modalSummary: document.getElementById('modal-summary'),
    modalBody: document.getElementById('modal-body'),
    insightsContainer: document.getElementById('insights-container'),
    coachContainer: document.getElementById('coach-container'),
    tabConversation: document.getElementById('tab-conversation'),
    tabInsights: document.getElementById('tab-insights'),
    tabCoach: document.getElementById('tab-coach'),
};

// Cache for coach analysis results
let cachedCoachSignals = {};

// Format numbers with commas
function formatNumber(num) {
    if (num === null || num === undefined || isNaN(num)) return '--';
    return new Intl.NumberFormat().format(num);
}

// Format relative time
function formatRelativeTime(dateString) {
    const date = new Date(dateString);
    const now = new Date();
    const diffMs = now - date;
    const diffSecs = Math.floor(diffMs / 1000);
    const diffMins = Math.floor(diffSecs / 60);
    const diffHours = Math.floor(diffMins / 60);
    const diffDays = Math.floor(diffHours / 24);

    if (diffSecs < 60) return 'just now';
    if (diffMins < 60) return `${diffMins}m ago`;
    if (diffHours < 24) return `${diffHours}h ago`;
    if (diffDays < 7) return `${diffDays}d ago`;

    return date.toLocaleDateString('en-US', {
        month: 'short',
        day: 'numeric',
        year: date.getFullYear() !== now.getFullYear() ? 'numeric' : undefined
    });
}

// Format full datetime
function formatDateTime(dateString) {
    const date = new Date(dateString);
    return date.toLocaleString('en-US', {
        month: 'short',
        day: 'numeric',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit'
    });
}

// Truncate project path for display
function formatProjectPath(path) {
    const home = '/Users/';
    if (path.startsWith(home)) {
        const afterHome = path.slice(home.length);
        const firstSlash = afterHome.indexOf('/');
        if (firstSlash > 0) {
            return '~' + afterHome.slice(firstSlash);
        }
    }
    return path;
}

// Get last segment of path
function getProjectName(path) {
    const parts = path.split('/').filter(Boolean);
    return parts[parts.length - 1] || path;
}

// Escape HTML to prevent XSS
function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// Truncate text
function truncateText(text, maxLength = 500) {
    if (text.length <= maxLength) return text;
    return text.slice(0, maxLength) + '...';
}

// Format tool input for display
function formatToolInput(input) {
    if (!input || Object.keys(input).length === 0) {
        return '(no parameters)';
    }
    try {
        return JSON.stringify(input, null, 2);
    } catch (e) {
        return String(input);
    }
}

// Toggle tool details visibility
function toggleToolDetails(element) {
    const details = element.querySelector('.tool-details');
    const icon = element.querySelector('.tool-expand-icon');
    if (details.style.display === 'none') {
        details.style.display = 'block';
        icon.textContent = '▼';
        element.classList.add('expanded');
    } else {
        details.style.display = 'none';
        icon.textContent = '▶';
        element.classList.remove('expanded');
    }
}

// Fetch and display stats
async function loadStats() {
    try {
        const response = await fetch(`${API_BASE}/api/stats`);
        if (!response.ok) throw new Error('Failed to fetch stats');

        const stats = await response.json();

        elements.totalSessions.textContent = formatNumber(stats.total_sessions);
        elements.totalMessages.textContent = formatNumber(stats.total_messages);
        elements.totalTokens.textContent = formatNumber(stats.total_output_tokens);
    } catch (error) {
        console.error('Error loading stats:', error);
        elements.totalSessions.textContent = '--';
        elements.totalMessages.textContent = '--';
        elements.totalTokens.textContent = '--';
    }
}

// Fetch and display projects
async function loadProjects() {
    try {
        const response = await fetch(`${API_BASE}/api/projects`);
        if (!response.ok) throw new Error('Failed to fetch projects');

        const data = await response.json();
        projects = data.projects;

        // Populate project filter dropdown
        elements.projectFilter.innerHTML = '<option value="">All Projects</option>';

        projects.forEach(proj => {
            const option = document.createElement('option');
            option.value = proj.path;
            option.textContent = `${getProjectName(proj.path)} (${proj.session_count})`;
            elements.projectFilter.appendChild(option);
        });

    } catch (error) {
        console.error('Error loading projects:', error);
    }
}

// Fetch and display sessions
async function loadSessions(search = '', project = '') {
    elements.sessionsList.innerHTML = '<div class="loading">Loading sessions...</div>';

    try {
        const params = new URLSearchParams();
        if (search) params.set('search', search);
        if (project) params.set('project', project);

        const url = params.toString()
            ? `${API_BASE}/api/sessions?${params}`
            : `${API_BASE}/api/sessions`;

        const response = await fetch(url);
        if (!response.ok) throw new Error('Failed to fetch sessions');

        const data = await response.json();

        // Update active projects count
        elements.activeProjects.textContent = formatNumber(data.total);

        if (data.sessions.length === 0) {
            elements.sessionsList.innerHTML = `
                <div class="empty-state">
                    <h3>No sessions found</h3>
                    <p>${search || project ? 'Try different filters' : 'Start a Claude Code session to see it here'}</p>
                </div>
            `;
            return;
        }

        // Render individual sessions (clickable)
        elements.sessionsList.innerHTML = data.sessions.map(session => `
            <div class="session-item" onclick="openSessionDetail('${escapeHtml(session.session_id)}')">
                <div class="session-project">${escapeHtml(formatProjectPath(session.project))}</div>
                <div class="session-prompt">${escapeHtml(session.last_prompt || '(no prompt)')}</div>
                <div class="session-meta">
                    <span>${formatRelativeTime(session.timestamp)}</span>
                    <span>${session.message_count} ${session.message_count === 1 ? 'message' : 'messages'}</span>
                    ${session.is_agent ? '<span class="agent-badge">Agent</span>' : ''}
                </div>
            </div>
        `).join('');

    } catch (error) {
        console.error('Error loading sessions:', error);
        elements.sessionsList.innerHTML = `
            <div class="empty-state">
                <h3>Error loading sessions</h3>
                <p>${escapeHtml(error.message)}</p>
            </div>
        `;
    }
}

// Open session detail from project path (find most recent session)
async function openSessionFromProject(projectPath) {
    try {
        // Fetch sessions for this project
        const response = await fetch(
            `${API_BASE}/api/projects/sessions?project_path=${encodeURIComponent(projectPath)}`
        );

        if (!response.ok) {
            const error = await response.json();
            alert(`Error: ${error.detail || 'Could not load project sessions'}`);
            return;
        }

        const data = await response.json();

        if (data.sessions.length === 0) {
            alert('No sessions found for this project');
            return;
        }

        // Open the most recent session
        const mostRecentSessionId = data.sessions[0].session_id;
        openSessionDetail(mostRecentSessionId);

    } catch (error) {
        console.error('Error loading project sessions:', error);
        alert(`Error: ${error.message}`);
    }
}

// Open session detail modal
async function openSessionDetail(sessionId) {
    currentSessionId = sessionId;

    // Show modal with loading state
    elements.modal.classList.add('active');
    elements.modalTitle.textContent = 'Loading...';
    elements.modalMeta.innerHTML = '<div class="loading">Loading session details...</div>';
    elements.modalSummary.innerHTML = '';
    elements.modalBody.innerHTML = '';

    // Reset to conversation tab
    switchTab('conversation');

    // Reset insights container
    if (elements.insightsContainer) {
        renderInsightsInitialState();
    }

    // Reset coach container
    if (elements.coachContainer) {
        renderCoachInitialState();
    }

    try {
        const response = await fetch(`${API_BASE}/api/sessions/${sessionId}`);
        if (!response.ok) throw new Error('Session not found');

        const data = await response.json();
        const session = data.session;

        // Store project path for skill creation
        currentSessionProject = session.project;

        // Store message count for long session warning
        currentSessionMessageCount = session.message_count || 0;

        // Update modal title
        elements.modalTitle.textContent = session.slug || 'Session Details';

        // Update metadata
        elements.modalMeta.innerHTML = `
            <div class="modal-meta-grid">
                <div class="modal-meta-item">
                    <span class="modal-meta-label">Session ID</span>
                    <span class="modal-meta-value">${escapeHtml(session.session_id)}</span>
                </div>
                <div class="modal-meta-item">
                    <span class="modal-meta-label">Project</span>
                    <span class="modal-meta-value">${escapeHtml(formatProjectPath(session.project))}</span>
                </div>
                <div class="modal-meta-item">
                    <span class="modal-meta-label">Messages</span>
                    <span class="modal-meta-value">${session.message_count}</span>
                </div>
                <div class="modal-meta-item">
                    <span class="modal-meta-label">Created</span>
                    <span class="modal-meta-value">${formatDateTime(session.created_at)}</span>
                </div>
                <div class="modal-meta-item">
                    <span class="modal-meta-label">Updated</span>
                    <span class="modal-meta-value">${formatDateTime(session.updated_at)}</span>
                </div>
            </div>
        `;

        // Update summary section
        elements.modalSummary.innerHTML = `
            <div class="summary-header">
                <h3>Summary</h3>
                <button class="btn-small" onclick="generateSummary()" id="generate-summary-btn">
                    Generate Summary
                </button>
            </div>
            <div class="summary-content" id="summary-content">
                <span class="summary-placeholder">Click "Generate Summary" to create an AI summary of this session.</span>
            </div>
        `;

        // Update messages with turn indices
        elements.modalBody.innerHTML = `
            <div class="messages-container">
                ${session.messages.map((msg, index) => renderMessage(msg, index)).join('')}
            </div>
        `;

        // Check if we have cached patterns for this session
        if (cachedPatterns[sessionId]) {
            renderPatterns(cachedPatterns[sessionId]);
        }

    } catch (error) {
        console.error('Error loading session:', error);
        elements.modalMeta.innerHTML = `
            <div class="empty-state">
                <h3>Error loading session</h3>
                <p>${escapeHtml(error.message)}</p>
            </div>
        `;
    }
}

// Render a single message with turn index for navigation
function renderMessage(msg, turnIndex) {
    const roleClass = msg.role === 'user' ? 'user' : 'assistant';
    const modelInfo = msg.model ? `<span class="message-model">${escapeHtml(msg.model)}</span>` : '';

    const toolsHtml = msg.tool_calls && msg.tool_calls.length > 0
        ? `<div class="message-tools">
            ${msg.tool_calls.map((tc, idx) => `
                <div class="tool-call" onclick="toggleToolDetails(this)">
                    <div class="tool-header">
                        <span class="tool-badge">${escapeHtml(tc.tool_name)}</span>
                        <span class="tool-expand-icon">▶</span>
                    </div>
                    <div class="tool-details" style="display: none;">
                        <pre class="tool-input">${escapeHtml(formatToolInput(tc.input))}</pre>
                    </div>
                </div>
            `).join('')}
           </div>`
        : '';

    return `
        <div class="message ${roleClass}" data-turn="${turnIndex}" id="turn-${turnIndex}">
            <div class="message-header">
                <span class="message-role">${msg.role}</span>
                ${modelInfo}
            </div>
            <div class="message-content">${escapeHtml(truncateText(msg.content, 1000))}</div>
            ${toolsHtml}
            <div class="message-timestamp">${formatDateTime(msg.timestamp)}</div>
        </div>
    `;
}

// Generate summary for current session
async function generateSummary(forceRegenerate = false) {
    if (!currentSessionId) return;

    const btn = document.getElementById('generate-summary-btn');
    const content = document.getElementById('summary-content');

    // Show loading state
    btn.disabled = true;
    btn.innerHTML = '<span class="loading-spinner"></span> Generating...';
    content.innerHTML = '<span class="summary-placeholder">Generating summary...</span>';

    try {
        const response = await fetch(`${API_BASE}/api/sessions/${currentSessionId}/summary`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ force_regenerate: forceRegenerate })
        });

        if (!response.ok) throw new Error('Failed to generate summary');

        const data = await response.json();

        if (data.error) {
            content.innerHTML = `<span class="summary-error">${escapeHtml(data.error)}</span>`;
            btn.textContent = 'Generate Summary';
        } else {
            const cachedIndicator = data.cached ? ' (cached)' : '';
            content.innerHTML = `${escapeHtml(data.summary)}`;
            btn.textContent = data.cached ? 'Regenerate' : 'Regenerate';
            btn.onclick = () => generateSummary(true);
        }

    } catch (error) {
        console.error('Error generating summary:', error);
        content.innerHTML = `<span class="summary-error">Error: ${escapeHtml(error.message)}</span>`;
        btn.textContent = 'Retry';
    }

    btn.disabled = false;
}

// Close modal
function closeModal() {
    elements.modal.classList.remove('active');
    currentSessionId = null;
    currentSessionProject = null;
}

// Debounce function for search
function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

// Event handlers
function setupEventHandlers() {
    // Search input with debounce
    const debouncedSearch = debounce(() => {
        loadSessions(elements.searchInput.value, elements.projectFilter.value);
    }, 300);

    elements.searchInput.addEventListener('input', debouncedSearch);

    // Project filter change
    elements.projectFilter.addEventListener('change', () => {
        loadSessions(elements.searchInput.value, elements.projectFilter.value);
    });

    // Refresh button
    elements.refreshBtn.addEventListener('click', () => {
        loadStats();
        loadProjects();
        loadSessions(elements.searchInput.value, elements.projectFilter.value);
    });

    // Enter key in search
    elements.searchInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            loadSessions(e.target.value, elements.projectFilter.value);
        }
    });

    // Close modal on outside click
    elements.modal.addEventListener('click', (e) => {
        if (e.target === elements.modal) {
            closeModal();
        }
    });

    // Close modal on Escape key
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && elements.modal.classList.contains('active')) {
            closeModal();
        }
    });
}

// ============================================
// Tab and Insights Functions
// ============================================

// Switch between conversation and insights tabs
function switchTab(tabName) {
    // Update tab buttons
    document.querySelectorAll('.tab-btn').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.tab === tabName);
    });

    // Update tab content
    document.querySelectorAll('.tab-content').forEach(content => {
        content.classList.toggle('active', content.id === `tab-${tabName}`);
    });
}

// Render initial state of insights tab
function renderInsightsInitialState() {
    if (!elements.insightsContainer) return;

    elements.insightsContainer.innerHTML = `
        <div class="insights-header">
            <h3>Session Insights</h3>
            <button class="btn-analyze" onclick="analyzeSession()" id="analyze-btn">
                Analyze Session
            </button>
        </div>
        <div class="insights-empty">
            <h4>No Analysis Yet</h4>
            <p>Click "Analyze Session" to detect patterns where things went wrong and generate skill suggestions.</p>
        </div>
    `;
}

// Analyze current session for patterns
async function analyzeSession() {
    if (!currentSessionId) return;

    const btn = document.getElementById('analyze-btn');
    const container = elements.insightsContainer;

    // Show loading state
    btn.disabled = true;
    btn.innerHTML = '<span class="loading-spinner"></span> Analyzing...';

    container.innerHTML = `
        <div class="insights-header">
            <h3>Session Insights</h3>
            <button class="btn-analyze" disabled id="analyze-btn">
                <span class="loading-spinner"></span> Analyzing...
            </button>
        </div>
        <div class="insights-loading">
            <div class="loading-spinner"></div>
            <p>Analyzing session for patterns...</p>
            <p style="font-size: 0.8rem; margin-top: 0.5rem;">This may take a moment.</p>
        </div>
    `;

    try {
        const response = await fetch(`${API_BASE}/api/sessions/${currentSessionId}/analyze`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' }
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Analysis failed');
        }

        const data = await response.json();

        // Cache the results
        cachedPatterns[currentSessionId] = data.patterns;

        // Render the patterns
        renderPatterns(data.patterns, data.cached);

    } catch (error) {
        console.error('Error analyzing session:', error);
        container.innerHTML = `
            <div class="insights-header">
                <h3>Session Insights</h3>
                <button class="btn-analyze" onclick="analyzeSession()" id="analyze-btn">
                    Retry Analysis
                </button>
            </div>
            <div class="insights-error">
                <strong>Analysis Failed</strong>
                <p>${escapeHtml(error.message)}</p>
            </div>
        `;
    }
}

// Render detected patterns
function renderPatterns(patterns, cached = false) {
    if (!elements.insightsContainer) return;

    const cachedIndicator = cached ? ' (cached)' : '';

    if (!patterns || patterns.length === 0) {
        elements.insightsContainer.innerHTML = `
            <div class="insights-header">
                <h3>Session Insights${cachedIndicator}</h3>
                <button class="btn-analyze" onclick="analyzeSession()" id="analyze-btn">
                    Re-analyze
                </button>
            </div>
            <div class="no-patterns">
                <div class="no-patterns-icon">&#10003;</div>
                <h4>No Learnings Found</h4>
                <p>This session didn't contain any detected patterns that suggest areas for improvement.</p>
            </div>
        `;
        return;
    }

    const patternsHtml = patterns.map((pattern, index) => renderPatternCard(pattern, index)).join('');

    elements.insightsContainer.innerHTML = `
        <div class="insights-header">
            <h3>Session Insights${cachedIndicator}</h3>
            <button class="btn-analyze" onclick="analyzeSession()" id="analyze-btn">
                Re-analyze
            </button>
        </div>
        <div class="patterns-list">
            ${patternsHtml}
        </div>
    `;
}

// Render a single pattern card
function renderPatternCard(pattern, index) {
    const typeLabel = pattern.type === 'user_correction' ? 'User Correction' : 'Rework Pattern';
    const verificationClass = pattern.verification_status === 'verified' ? 'verified' : 'detected';
    const verificationLabel = pattern.verification_status === 'verified' ? 'Verified' : 'Detected';

    const skill = pattern.suggested_skill || {};
    const skillContent = skill.content || '# Skill content not available';
    const skillScope = skill.scope || 'project';
    const scopeClass = skillScope === 'global' ? 'global' : 'project';
    const scopeLabel = skillScope === 'global' ? 'Global' : 'Project';

    return `
        <div class="pattern-card" id="pattern-${pattern.id}" data-pattern-id="${pattern.id}">
            <div class="pattern-header">
                <div class="pattern-info">
                    <div class="pattern-type ${pattern.type}">${typeLabel}</div>
                    <div class="pattern-description">${escapeHtml(pattern.description)}</div>
                </div>
                <div class="pattern-badges">
                    <span class="verification-badge ${verificationClass}">${verificationLabel}</span>
                    ${pattern.conversation_turn !== undefined ? `
                        <button class="turn-link" onclick="jumpToTurn(${pattern.conversation_turn})">
                            Turn ${pattern.conversation_turn + 1}
                        </button>
                    ` : ''}
                </div>
            </div>
            <div class="skill-preview">
                <div class="skill-preview-header">
                    <h4>Suggested Skill</h4>
                    <span class="scope-badge ${scopeClass}">${scopeLabel}</span>
                </div>
                <textarea
                    class="skill-textarea"
                    id="skill-content-${pattern.id}"
                    placeholder="Skill content..."
                >${escapeHtml(skillContent)}</textarea>
                <div class="skill-actions">
                    <button class="btn-skip" onclick="skipPattern('${pattern.id}')">Skip</button>
                    <button class="btn-create-skill" onclick="createSkill('${pattern.id}', '${skillScope}')">
                        Create Skill
                    </button>
                </div>
            </div>
        </div>
    `;
}

// Jump to a specific turn in the conversation
function jumpToTurn(turnIndex) {
    // Switch to conversation tab
    switchTab('conversation');

    // Find the message element
    const messageEl = document.getElementById(`turn-${turnIndex}`);
    if (messageEl) {
        // Scroll to the message
        messageEl.scrollIntoView({ behavior: 'smooth', block: 'center' });

        // Add highlight effect
        messageEl.classList.add('highlighted');

        // Remove highlight after animation
        setTimeout(() => {
            messageEl.classList.remove('highlighted');
        }, 2000);
    }
}

// Skip a pattern (mark as skipped, Phase 3 will handle persistence)
function skipPattern(patternId) {
    const card = document.getElementById(`pattern-${patternId}`);
    if (card) {
        card.classList.add('skipped');

        // Disable buttons
        const createBtn = card.querySelector('.btn-create-skill');
        const skipBtn = card.querySelector('.btn-skip');
        if (createBtn) createBtn.disabled = true;
        if (skipBtn) {
            skipBtn.disabled = true;
            skipBtn.textContent = 'Skipped';
        }
    }
}

// Create skill - calls API to write skill file
async function createSkill(patternId, scope, overwrite = false) {
    const textarea = document.getElementById(`skill-content-${patternId}`);
    const skillContent = textarea ? textarea.value : '';

    if (!skillContent.trim()) {
        alert('Skill content cannot be empty');
        return;
    }

    const card = document.getElementById(`pattern-${patternId}`);
    const createBtn = card ? card.querySelector('.btn-create-skill') : null;
    const skipBtn = card ? card.querySelector('.btn-skip') : null;

    // Extract skill name from content (look for name: in frontmatter or first heading)
    let skillName = extractSkillName(skillContent);
    if (!skillName) {
        skillName = `learning-${patternId}`;
    }

    // Show loading state
    if (createBtn) {
        createBtn.disabled = true;
        createBtn.innerHTML = '<span class="loading-spinner"></span> Creating...';
    }

    try {
        const response = await fetch(`${API_BASE}/api/skills/create`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                session_id: currentSessionId,
                pattern_id: patternId,
                skill_name: skillName,
                skill_content: skillContent,
                scope: scope,
                project_path: currentSessionProject,
                overwrite: overwrite,
            }),
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Failed to create skill');
        }

        const data = await response.json();

        // Handle conflict
        if (data.conflict) {
            showConflictDialog(patternId, scope, skillName, skillContent, data.conflict.existing_content, data.path);
            if (createBtn) {
                createBtn.disabled = false;
                createBtn.textContent = 'Create Skill';
            }
            return;
        }

        // Handle error
        if (data.error) {
            showSkillError(patternId, data.error, skillContent);
            if (createBtn) {
                createBtn.disabled = false;
                createBtn.textContent = 'Retry';
            }
            return;
        }

        // Success
        if (card) {
            card.classList.add('created');
            if (createBtn) {
                createBtn.disabled = true;
                createBtn.textContent = data.merged ? 'Updated' : 'Created';
            }
            if (skipBtn) skipBtn.disabled = true;

            // Show success message with path
            const actionsDiv = card.querySelector('.skill-actions');
            if (actionsDiv) {
                const pathInfo = document.createElement('div');
                pathInfo.className = 'skill-path-info';
                pathInfo.innerHTML = `<span class="success-icon">&#10003;</span> Saved to: <code>${escapeHtml(data.path)}</code>`;
                actionsDiv.appendChild(pathInfo);
            }
        }

    } catch (error) {
        console.error('Error creating skill:', error);
        if (createBtn) {
            createBtn.disabled = false;
            createBtn.textContent = 'Retry';
        }
        alert(`Failed to create skill: ${error.message}`);
    }
}

// Extract skill name from SKILL.md content
function extractSkillName(content) {
    // Try YAML frontmatter first
    const frontmatterMatch = content.match(/^---\s*\n([\s\S]*?)\n---/);
    if (frontmatterMatch) {
        const nameMatch = frontmatterMatch[1].match(/^name:\s*(.+)$/m);
        if (nameMatch) {
            return nameMatch[1].trim().replace(/^["']|["']$/g, '');
        }
    }

    // Fall back to first heading
    const headingMatch = content.match(/^#\s+(.+)$/m);
    if (headingMatch) {
        // Convert to kebab-case
        return headingMatch[1]
            .trim()
            .replace(/[^\w\s-]/g, '')
            .replace(/[\s_]+/g, '-')
            .toLowerCase();
    }

    return null;
}

// Show conflict dialog for existing skill
function showConflictDialog(patternId, scope, skillName, newContent, existingContent, path) {
    const card = document.getElementById(`pattern-${patternId}`);
    if (!card) return;

    // Create conflict UI
    const conflictHtml = `
        <div class="skill-conflict">
            <div class="conflict-header">
                <span class="conflict-icon">&#9888;</span>
                <strong>Skill Already Exists</strong>
            </div>
            <p>A skill named "${escapeHtml(skillName)}" already exists at:</p>
            <code>${escapeHtml(path)}</code>
            <div class="conflict-options">
                <button class="btn-view-existing" onclick="toggleExistingContent('${patternId}')">
                    View Existing
                </button>
                <button class="btn-overwrite" onclick="createSkill('${patternId}', '${scope}', true)">
                    Overwrite
                </button>
                <button class="btn-cancel-conflict" onclick="cancelConflict('${patternId}')">
                    Cancel
                </button>
            </div>
            <div class="existing-content-container" id="existing-content-${patternId}" style="display: none;">
                <h5>Existing Content:</h5>
                <pre class="existing-content">${escapeHtml(existingContent)}</pre>
            </div>
        </div>
    `;

    // Find or create conflict container
    let conflictContainer = card.querySelector('.skill-conflict-container');
    if (!conflictContainer) {
        conflictContainer = document.createElement('div');
        conflictContainer.className = 'skill-conflict-container';
        const skillPreview = card.querySelector('.skill-preview');
        if (skillPreview) {
            skillPreview.appendChild(conflictContainer);
        }
    }

    conflictContainer.innerHTML = conflictHtml;
}

// Toggle visibility of existing content in conflict dialog
function toggleExistingContent(patternId) {
    const container = document.getElementById(`existing-content-${patternId}`);
    if (container) {
        container.style.display = container.style.display === 'none' ? 'block' : 'none';
    }
}

// Cancel conflict resolution
function cancelConflict(patternId) {
    const card = document.getElementById(`pattern-${patternId}`);
    if (!card) return;

    const conflictContainer = card.querySelector('.skill-conflict-container');
    if (conflictContainer) {
        conflictContainer.remove();
    }
}

// Show error with option to copy content for manual creation
function showSkillError(patternId, errorMessage, skillContent) {
    const card = document.getElementById(`pattern-${patternId}`);
    if (!card) return;

    const errorHtml = `
        <div class="skill-error">
            <div class="error-header">
                <span class="error-icon">&#10060;</span>
                <strong>Failed to Create Skill</strong>
            </div>
            <p>${escapeHtml(errorMessage)}</p>
            <p>You can copy the content below and create the file manually:</p>
            <button class="btn-copy-content" onclick="copySkillContent('${patternId}')">
                Copy Content
            </button>
        </div>
    `;

    // Store content for copy
    card.dataset.skillContent = skillContent;

    let errorContainer = card.querySelector('.skill-error-container');
    if (!errorContainer) {
        errorContainer = document.createElement('div');
        errorContainer.className = 'skill-error-container';
        const skillPreview = card.querySelector('.skill-preview');
        if (skillPreview) {
            skillPreview.appendChild(errorContainer);
        }
    }

    errorContainer.innerHTML = errorHtml;
}

// Copy skill content to clipboard
async function copySkillContent(patternId) {
    const card = document.getElementById(`pattern-${patternId}`);
    if (!card) return;

    const content = card.dataset.skillContent || '';
    try {
        await navigator.clipboard.writeText(content);
        alert('Skill content copied to clipboard!');
    } catch (err) {
        console.error('Failed to copy:', err);
        // Fallback: select textarea content
        const textarea = document.getElementById(`skill-content-${patternId}`);
        if (textarea) {
            textarea.select();
            alert('Please copy the selected content manually (Ctrl+C / Cmd+C)');
        }
    }
}

// ============================================
// Prompt Coach Functions
// ============================================

// Track current session message count for long session warning
let currentSessionMessageCount = 0;

// Render initial state of coach tab
function renderCoachInitialState() {
    if (!elements.coachContainer) return;

    elements.coachContainer.innerHTML = `
        <div class="coach-header">
            <h3>Prompt Coach</h3>
            <button class="btn-analyze" onclick="analyzeCoach()" id="coach-analyze-btn">
                Analyze Prompts
            </button>
        </div>
        <div class="coach-description">
            <p>The Prompt Coach analyzes your prompts to find patterns where things went wrong and suggests improvements.</p>
            <p>It detects:</p>
            <ul>
                <li><strong>Corrections</strong> - Where you had to correct Claude's understanding</li>
                <li><strong>Ambiguity</strong> - Where Claude needed clarification</li>
                <li><strong>Inefficiency</strong> - Where prompts led to excessive tool usage</li>
            </ul>
        </div>
        <div class="coach-empty">
            <h4>No Analysis Yet</h4>
            <p>Click "Analyze Prompts" to detect signals that could help improve your prompting.</p>
        </div>
    `;
}

// Show long session warning modal
function showLongSessionWarning(messageCount, callback) {
    const estimatedCost = (messageCount * 0.001).toFixed(2); // Rough estimate

    const warningHtml = `
        <div class="long-session-warning">
            <div class="warning-header">
                <span class="warning-icon">!</span>
                <strong>Long Session Detected</strong>
            </div>
            <p>This session has <strong>${messageCount} messages</strong>.</p>
            <p>LLM analysis may take longer and cost more for long sessions.</p>
            <p class="cost-estimate">Estimated cost: ~$${estimatedCost}</p>
            <div class="warning-options">
                <button class="btn-warning-option primary" onclick="handleLongSessionChoice('all')">
                    Analyze All
                </button>
                <button class="btn-warning-option" onclick="handleLongSessionChoice('sample')">
                    Sample First 50
                </button>
                <button class="btn-warning-option cancel" onclick="handleLongSessionChoice('cancel')">
                    Cancel
                </button>
            </div>
        </div>
    `;

    // Store callback for use by handler
    window._longSessionCallback = callback;

    // Insert warning into container
    const container = elements.coachContainer;
    container.innerHTML = `
        <div class="coach-header">
            <h3>Prompt Coach</h3>
        </div>
        ${warningHtml}
    `;
}

// Handle long session choice
function handleLongSessionChoice(choice) {
    const callback = window._longSessionCallback;
    delete window._longSessionCallback;

    if (choice === 'cancel') {
        renderCoachInitialState();
        return;
    }

    if (callback) {
        callback(choice === 'sample');
    }
}

// Analyze current session for coach signals
async function analyzeCoach() {
    if (!currentSessionId) return;

    // Check for long session (>100 messages)
    if (currentSessionMessageCount > 100) {
        showLongSessionWarning(currentSessionMessageCount, (sampleOnly) => {
            doCoachAnalysis(sampleOnly);
        });
        return;
    }

    doCoachAnalysis(false);
}

// Actually perform the coach analysis
async function doCoachAnalysis(sampleOnly = false) {
    if (!currentSessionId) return;

    const container = elements.coachContainer;

    // Show loading state
    container.innerHTML = `
        <div class="coach-header">
            <h3>Prompt Coach</h3>
            <button class="btn-analyze" disabled id="coach-analyze-btn">
                <span class="loading-spinner"></span> Analyzing...
            </button>
        </div>
        <div class="coach-loading">
            <div class="loading-spinner"></div>
            <p>Analyzing prompts for improvement signals...</p>
            <p class="loading-substatus">Running heuristic detection...</p>
        </div>
    `;

    try {
        // First, run heuristic analysis
        const response = await fetch(`${API_BASE}/api/coach/analyze/${currentSessionId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ run_llm: true })
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Analysis failed');
        }

        const data = await response.json();

        // Cache the results
        cachedCoachSignals[currentSessionId] = data.signals;

        // Render results with LLM data if available
        renderCoachResults(data);

    } catch (error) {
        console.error('Error analyzing session:', error);
        container.innerHTML = `
            <div class="coach-header">
                <h3>Prompt Coach</h3>
                <button class="btn-analyze" onclick="analyzeCoach()" id="coach-analyze-btn">
                    Retry Analysis
                </button>
            </div>
            <div class="coach-error">
                <strong>Analysis Failed</strong>
                <p>${escapeHtml(error.message)}</p>
            </div>
        `;
    }
}

// Render comprehensive coach results with pattern dashboard and issues
function renderCoachResults(data) {
    if (!elements.coachContainer) return;

    const cachedIndicator = data.cached ? ' (cached)' : '';
    const { signals, patterns, issues, flagged_count, analyzed_count } = data;

    // Collect all suggested rules for "Merge All" functionality
    currentSuggestedRules = [];
    if (issues && issues.length > 0) {
        issues.forEach(issue => {
            if (issue.suggested_rule) {
                currentSuggestedRules.push({
                    id: issue.id,
                    rule: issue.suggested_rule,
                });
            }
        });
    }

    // No signals detected
    if (!signals || signals.length === 0) {
        elements.coachContainer.innerHTML = `
            <div class="coach-header">
                <h3>Prompt Coach${cachedIndicator}</h3>
                <button class="btn-analyze" onclick="analyzeCoach()" id="coach-analyze-btn">
                    Re-analyze
                </button>
            </div>
            <div class="coach-success">
                <div class="success-icon">&#10003;</div>
                <h4>No Signals Detected</h4>
                <p>This session didn't contain any detectable patterns that suggest areas for improvement. Great prompting!</p>
            </div>
        `;
        return;
    }

    // Build pattern dashboard cards
    const patternDashboardHtml = renderPatternDashboard(patterns);

    // Build issues list with before/after
    const issuesHtml = issues && issues.length > 0
        ? renderCoachIssuesList(issues)
        : renderBasicSignalsList(signals);

    // Build suggested rules summary
    const rulesSummaryHtml = renderSuggestedRulesSummary(currentSuggestedRules);

    elements.coachContainer.innerHTML = `
        <div class="coach-header">
            <h3>Prompt Coach${cachedIndicator}</h3>
            <button class="btn-analyze" onclick="analyzeCoach()" id="coach-analyze-btn">
                Re-analyze
            </button>
        </div>
        ${patternDashboardHtml}
        <div class="coach-issues-section">
            <h4 class="section-title">Issues Found (${flagged_count})</h4>
            ${analyzed_count > 0 ? `<p class="analysis-status">${analyzed_count} analyzed with AI suggestions</p>` : ''}
            ${issuesHtml}
        </div>
        ${rulesSummaryHtml}
    `;
}

// Render suggested rules summary section
function renderSuggestedRulesSummary(rules) {
    if (!rules || rules.length === 0) {
        return '';
    }

    const uniqueRules = [...new Set(rules.map(r => r.rule))];

    const rulesListHtml = uniqueRules.map((rule, index) => `
        <div class="suggested-rule-item">
            <span class="rule-number">${index + 1}.</span>
            <span class="rule-text">${escapeHtml(truncateText(rule, 150))}</span>
        </div>
    `).join('');

    return `
        <div class="suggested-rules-summary">
            <div class="summary-header">
                <h4 class="section-title">Suggested Rules (${uniqueRules.length})</h4>
                ${uniqueRules.length > 1 ? `
                    <button class="btn-merge-all" onclick="mergeAllRules()">
                        Merge All to CLAUDE.md
                    </button>
                ` : ''}
            </div>
            <div class="suggested-rules-list">
                ${rulesListHtml}
            </div>
        </div>
    `;
}

// Merge all suggested rules at once
async function mergeAllRules() {
    if (!currentSessionProject) {
        alert('Project path not available. Cannot merge rules.');
        return;
    }

    if (currentSuggestedRules.length === 0) {
        alert('No rules to merge.');
        return;
    }

    // Get unique rules
    const uniqueRules = [...new Set(currentSuggestedRules.map(r => r.rule))];

    // Combine all rules into one content block
    const combinedRules = uniqueRules.join('\n\n');

    // Open merge modal with combined rules
    await openMergeModal('all', combinedRules);
}

// Render pattern dashboard with category cards
function renderPatternDashboard(patterns) {
    if (!patterns || patterns.length === 0) {
        return '';
    }

    // Define pattern labels and colors
    const patternLabels = {
        'missing_context': 'Missing Context',
        'vague_goal': 'Vague Goals',
        'inefficient_prompt': 'Inefficient Prompts',
        'ambiguous_instruction': 'Ambiguous Instructions',
        'correction': 'Corrections',
        'ambiguity': 'Ambiguity',
        'inefficiency': 'Inefficiency',
    };

    const cards = patterns.map(p => {
        const label = patternLabels[p.category] || p.category;
        return `
            <div class="pattern-dashboard-card ${p.category}">
                <div class="pattern-card-label">${escapeHtml(label)}</div>
                <div class="pattern-card-count">${p.count}x</div>
            </div>
        `;
    }).join('');

    return `
        <div class="pattern-dashboard">
            <h4 class="section-title">Pattern Dashboard</h4>
            <div class="pattern-dashboard-grid">
                ${cards}
            </div>
        </div>
    `;
}

// Render issues list with before/after examples
function renderCoachIssuesList(issues) {
    const issueCards = issues.map(issue => renderCoachIssueCard(issue)).join('');
    return `<div class="coach-issues-list">${issueCards}</div>`;
}

// Render a single issue card with before/after and feedback
function renderCoachIssueCard(issue) {
    const patternLabel = issue.pattern || 'Unknown';
    const patternClass = (issue.pattern || 'unknown').replace(/_/g, '-');

    return `
        <div class="coach-issue-card" id="issue-${issue.id}" data-issue-id="${issue.id}">
            <div class="issue-header">
                <div class="issue-meta">
                    <span class="issue-turn-badge" onclick="jumpToTurn(${issue.turn})">Turn ${issue.turn + 1}</span>
                    <span class="issue-pattern-badge ${patternClass}">${escapeHtml(patternLabel.replace(/_/g, ' '))}</span>
                </div>
                <div class="issue-feedback">
                    <button class="feedback-btn thumbs-up" onclick="submitFeedback(${issue.id}, true)" title="Helpful">
                        <span class="feedback-icon">&#128077;</span>
                    </button>
                    <button class="feedback-btn thumbs-down" onclick="submitFeedback(${issue.id}, false)" title="Not helpful">
                        <span class="feedback-icon">&#128078;</span>
                    </button>
                </div>
            </div>
            <div class="issue-comparison">
                <div class="issue-before">
                    <div class="comparison-label">Bad:</div>
                    <div class="comparison-content">${escapeHtml(truncateText(issue.original, 300))}</div>
                </div>
                ${issue.improved ? `
                <div class="issue-after">
                    <div class="comparison-label">Better:</div>
                    <div class="comparison-content">${escapeHtml(truncateText(issue.improved, 300))}</div>
                </div>
                ` : ''}
                ${issue.explanation ? `
                <div class="issue-explanation">
                    <div class="comparison-label">Why:</div>
                    <div class="comparison-content explanation-text">${escapeHtml(issue.explanation)}</div>
                </div>
                ` : ''}
            </div>
            ${issue.suggested_rule ? `
            <div class="issue-rule">
                <button class="btn-suggest-rule" onclick="showSuggestedRule(${issue.id}, '${escapeHtml(issue.suggested_rule).replace(/'/g, "\\'")}')">
                    Suggest Rule
                </button>
            </div>
            ` : ''}
        </div>
    `;
}

// Render basic signals list (fallback when no LLM analysis)
function renderBasicSignalsList(signals) {
    const signalsHtml = signals.map((signal, index) => renderCoachSignalCard(signal, index)).join('');
    return `
        <div class="coach-signals-list">
            <p class="coach-tip">Click on a signal to jump to that message in the conversation.</p>
            ${signalsHtml}
        </div>
    `;
}

// Render a single coach signal card (basic view without LLM analysis)
function renderCoachSignalCard(signal, index) {
    const typeLabels = {
        'correction': 'Correction',
        'ambiguity': 'Ambiguity',
        'inefficiency': 'Inefficiency',
    };
    const typeLabel = typeLabels[signal.signal_type] || signal.signal_type;

    const keywordsHtml = signal.keywords && signal.keywords.length > 0
        ? `<div class="signal-keywords">${signal.keywords.map(k => `<span class="keyword-tag">${escapeHtml(k)}</span>`).join('')}</div>`
        : '';

    return `
        <div class="coach-signal-card ${signal.signal_type}" onclick="jumpToTurn(${signal.message_index})">
            <div class="signal-header">
                <span class="signal-type ${signal.signal_type}">${typeLabel}</span>
                <span class="signal-turn">Turn ${signal.message_index + 1}</span>
            </div>
            <div class="signal-prompt">${escapeHtml(truncateText(signal.original_prompt, 200))}</div>
            ${keywordsHtml}
        </div>
    `;
}

// Submit feedback for an issue
async function submitFeedback(analysisId, helpful) {
    const issueCard = document.getElementById(`issue-${analysisId}`);
    if (!issueCard) return;

    const feedbackBtns = issueCard.querySelectorAll('.feedback-btn');
    feedbackBtns.forEach(btn => btn.disabled = true);

    try {
        const response = await fetch(`${API_BASE}/api/coach/feedback`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                analysis_id: analysisId,
                helpful: helpful,
            }),
        });

        if (!response.ok) {
            throw new Error('Failed to submit feedback');
        }

        const data = await response.json();

        if (data.success) {
            // Mark the button as selected
            const selectedBtn = helpful
                ? issueCard.querySelector('.thumbs-up')
                : issueCard.querySelector('.thumbs-down');

            feedbackBtns.forEach(btn => btn.classList.remove('selected'));
            if (selectedBtn) {
                selectedBtn.classList.add('selected');
            }

            // Show confirmation
            const feedbackDiv = issueCard.querySelector('.issue-feedback');
            if (feedbackDiv) {
                feedbackDiv.innerHTML = `<span class="feedback-thanks">Thanks for feedback!</span>`;
            }
        }
    } catch (error) {
        console.error('Error submitting feedback:', error);
        feedbackBtns.forEach(btn => btn.disabled = false);
    }
}

// Show suggested rule in merge modal
async function showSuggestedRule(issueId, rule) {
    if (!currentSessionProject) {
        alert('Project path not available. Cannot suggest rule.');
        return;
    }

    // Decode the rule (it was escaped for HTML)
    const decodedRule = rule.replace(/\\'/g, "'");

    // Show the merge modal
    await openMergeModal(issueId, decodedRule);
}

// Track all suggested rules from the current analysis for "Merge All" functionality
let currentSuggestedRules = [];

// Open the merge modal for a single rule
async function openMergeModal(issueId, ruleContent) {
    // Fetch current CLAUDE.md content
    const claudeMdData = await fetchClaudeMd(currentSessionProject);

    // Create and show the modal
    const modal = createMergeModal(issueId, ruleContent, claudeMdData);
    document.body.appendChild(modal);

    // Add event listeners
    modal.querySelector('.merge-modal-close').addEventListener('click', () => closeMergeModal(modal));
    modal.querySelector('.btn-merge-cancel').addEventListener('click', () => closeMergeModal(modal));
    modal.querySelector('.btn-merge-apply').addEventListener('click', () => applyRule(modal, issueId, ruleContent));

    // Close on outside click
    modal.addEventListener('click', (e) => {
        if (e.target === modal) {
            closeMergeModal(modal);
        }
    });

    // Close on Escape
    const escapeHandler = (e) => {
        if (e.key === 'Escape') {
            closeMergeModal(modal);
            document.removeEventListener('keydown', escapeHandler);
        }
    };
    document.addEventListener('keydown', escapeHandler);
}

// Fetch CLAUDE.md content from API
async function fetchClaudeMd(projectPath) {
    try {
        const response = await fetch(`${API_BASE}/api/coach/claude-md?project_path=${encodeURIComponent(projectPath)}`);
        if (!response.ok) {
            throw new Error('Failed to fetch CLAUDE.md');
        }
        return await response.json();
    } catch (error) {
        console.error('Error fetching CLAUDE.md:', error);
        return {
            exists: false,
            path: `${projectPath}/CLAUDE.md`,
            content: null,
            error: error.message,
        };
    }
}

// Create the merge modal HTML
function createMergeModal(issueId, ruleContent, claudeMdData) {
    const modal = document.createElement('div');
    modal.className = 'merge-modal';
    modal.id = `merge-modal-${issueId}`;

    const existingContent = claudeMdData.exists && claudeMdData.content
        ? claudeMdData.content
        : '';

    const hasExisting = claudeMdData.exists && claudeMdData.content;
    const sectionHeader = '## Prompting Best Practices';

    // Build the diff preview
    let diffPreview = '';
    if (hasExisting) {
        // Show existing content with proposed addition
        const existingLines = existingContent.split('\n');
        const existingHtml = existingLines.map(line => `<div class="diff-line existing">${escapeHtml(line)}</div>`).join('');

        // Show the addition
        const additionLines = ruleContent.split('\n');
        const additionHtml = additionLines.map(line => `<div class="diff-line addition">+ ${escapeHtml(line)}</div>`).join('');

        diffPreview = `
            <div class="diff-section">
                <div class="diff-label">Current CLAUDE.md:</div>
                <div class="diff-content existing-content">
                    ${existingHtml}
                </div>
            </div>
            <div class="diff-section">
                <div class="diff-label">Proposed Addition (${sectionHeader}):</div>
                <div class="diff-content addition-content">
                    ${additionHtml}
                </div>
            </div>
        `;
    } else {
        // Show what will be created
        const newContent = `# Project Rules\n\n${sectionHeader}\n\n${ruleContent}`;
        const newLines = newContent.split('\n');
        const newHtml = newLines.map(line => `<div class="diff-line addition">+ ${escapeHtml(line)}</div>`).join('');

        diffPreview = `
            <div class="diff-section">
                <div class="diff-label">New CLAUDE.md will be created:</div>
                <div class="diff-content addition-content">
                    ${newHtml}
                </div>
            </div>
        `;
    }

    modal.innerHTML = `
        <div class="merge-modal-content">
            <div class="merge-modal-header">
                <h3>Merge Rule into CLAUDE.md</h3>
                <button class="merge-modal-close">&times;</button>
            </div>
            <div class="merge-modal-body">
                ${claudeMdData.error ? `
                    <div class="merge-error">
                        <strong>Warning:</strong> ${escapeHtml(claudeMdData.error)}
                    </div>
                ` : ''}
                <div class="merge-path">
                    <span class="path-label">Path:</span>
                    <code>${escapeHtml(claudeMdData.path)}</code>
                </div>
                <div class="merge-diff-container">
                    ${diffPreview}
                </div>
                <div class="merge-rule-preview">
                    <div class="rule-preview-label">Rule to add:</div>
                    <textarea class="rule-edit-textarea" id="rule-edit-${issueId}">${escapeHtml(ruleContent)}</textarea>
                </div>
            </div>
            <div class="merge-modal-footer">
                <button class="btn-merge-cancel">Cancel</button>
                <button class="btn-merge-apply">Apply to CLAUDE.md</button>
            </div>
        </div>
    `;

    return modal;
}

// Close the merge modal
function closeMergeModal(modal) {
    if (modal && modal.parentNode) {
        modal.parentNode.removeChild(modal);
    }
}

// Apply the rule to CLAUDE.md
async function applyRule(modal, issueId, originalRule) {
    const applyBtn = modal.querySelector('.btn-merge-apply');
    const textarea = modal.querySelector(`#rule-edit-${issueId}`);
    const ruleContent = textarea ? textarea.value : originalRule;

    // Show loading state
    applyBtn.disabled = true;
    applyBtn.innerHTML = '<span class="loading-spinner"></span> Applying...';

    try {
        const response = await fetch(`${API_BASE}/api/coach/apply-rule`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                session_id: currentSessionId,
                rule_content: ruleContent,
                project_path: currentSessionProject,
            }),
        });

        const data = await response.json();

        if (!response.ok || !data.applied) {
            throw new Error(data.error || 'Failed to apply rule');
        }

        // Success - show confirmation
        closeMergeModal(modal);

        // Update the issue card to show rule was applied
        const issueCard = document.getElementById(`issue-${issueId}`);
        if (issueCard) {
            const ruleDiv = issueCard.querySelector('.issue-rule');
            if (ruleDiv) {
                const statusText = data.created_new
                    ? 'Created CLAUDE.md with rule'
                    : data.backup_created
                        ? 'Added rule (backup created)'
                        : 'Added rule';

                ruleDiv.innerHTML = `
                    <div class="rule-applied-success">
                        <span class="success-icon">&#10003;</span>
                        <span>${statusText}</span>
                    </div>
                `;
            }
        }

        // Show success notification
        showNotification('Rule applied successfully!', 'success');

    } catch (error) {
        console.error('Error applying rule:', error);
        applyBtn.disabled = false;
        applyBtn.textContent = 'Apply to CLAUDE.md';

        // Show error in modal
        const errorDiv = modal.querySelector('.merge-error') || document.createElement('div');
        errorDiv.className = 'merge-error';
        errorDiv.innerHTML = `<strong>Error:</strong> ${escapeHtml(error.message)}`;
        if (!modal.querySelector('.merge-error')) {
            modal.querySelector('.merge-modal-body').prepend(errorDiv);
        }

        // Also show option to copy content
        showCopyFallback(modal, ruleContent);
    }
}

// Show copy fallback when write fails
function showCopyFallback(modal, ruleContent) {
    const existingFallback = modal.querySelector('.copy-fallback');
    if (existingFallback) return;

    const fallbackDiv = document.createElement('div');
    fallbackDiv.className = 'copy-fallback';
    fallbackDiv.innerHTML = `
        <p>You can copy the rule content and add it manually:</p>
        <button class="btn-copy-rule" onclick="copyRuleToClipboard('${escapeHtml(ruleContent).replace(/'/g, "\\'")}')">
            Copy Rule Content
        </button>
    `;
    modal.querySelector('.merge-modal-body').appendChild(fallbackDiv);
}

// Copy rule content to clipboard
async function copyRuleToClipboard(ruleContent) {
    try {
        await navigator.clipboard.writeText(ruleContent);
        showNotification('Copied to clipboard!', 'success');
    } catch (err) {
        console.error('Failed to copy:', err);
        showNotification('Failed to copy. Please select and copy manually.', 'error');
    }
}

// Show a temporary notification
function showNotification(message, type = 'info') {
    const notification = document.createElement('div');
    notification.className = `notification notification-${type}`;
    notification.textContent = message;

    document.body.appendChild(notification);

    // Auto-remove after 3 seconds
    setTimeout(() => {
        notification.classList.add('fade-out');
        setTimeout(() => {
            if (notification.parentNode) {
                notification.parentNode.removeChild(notification);
            }
        }, 300);
    }, 3000);
}

// Legacy function for backward compatibility
function renderCoachSignals(signals, cached = false) {
    renderCoachResults({
        signals: signals,
        cached: cached,
        patterns: [],
        issues: [],
        flagged_count: signals ? signals.length : 0,
        analyzed_count: 0,
    });
}

// Initialize app
async function init() {
    setupEventHandlers();
    await Promise.all([
        loadStats(),
        loadProjects(),
        loadSessions()
    ]);
}

// Run on page load
document.addEventListener('DOMContentLoaded', init);
