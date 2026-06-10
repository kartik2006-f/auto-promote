/**
 * app.js — Frontend logic for the Auto-Marketer web UI.
 *
 * Handles:
 * - URL submission and validation
 * - Pipeline execution with progress updates
 * - Result rendering (image, caption, timings)
 * - Download and copy actions
 * - Background particle animation
 */

// ── State ──────────────────────────────────────────────────────────────────

let currentResult = null;
let isRunning = false;

// ── DOM Helpers ────────────────────────────────────────────────────────────

const $ = (id) => document.getElementById(id);

// ── Particles Background ──────────────────────────────────────────────────

function initParticles() {
    const container = $('particles');
    if (!container) return;

    const colors = [
        'rgba(102, 126, 234, 0.3)',
        'rgba(118, 75, 162, 0.25)',
        'rgba(240, 147, 251, 0.2)',
        'rgba(79, 172, 254, 0.25)',
        'rgba(0, 242, 254, 0.2)',
    ];

    for (let i = 0; i < 30; i++) {
        const particle = document.createElement('div');
        particle.classList.add('particle');

        const size = Math.random() * 4 + 1;
        const left = Math.random() * 100;
        const delay = Math.random() * 20;
        const duration = Math.random() * 15 + 15;
        const color = colors[Math.floor(Math.random() * colors.length)];

        particle.style.cssText = `
            width: ${size}px;
            height: ${size}px;
            left: ${left}%;
            background: ${color};
            animation-delay: ${delay}s;
            animation-duration: ${duration}s;
            box-shadow: 0 0 ${size * 3}px ${color};
        `;

        container.appendChild(particle);
    }
}

// ── Pipeline Control ──────────────────────────────────────────────────────

async function startPipeline() {
    if (isRunning) return;

    const input = $('url-input');
    const url = input.value.trim();

    if (!url) {
        input.focus();
        showToast('Please paste a URL first');
        return;
    }

    // Basic URL validation
    if (!url.match(/^https?:\/\/.+/i) && !url.match(/^[\w.-]+\.\w+/)) {
        showToast('Please enter a valid URL');
        return;
    }

    isRunning = true;

    // UI state transitions
    const btn = $('generate-btn');
    btn.disabled = true;
    btn.classList.add('loading');

    $('results-section').classList.add('hidden');
    $('pipeline-section').classList.remove('hidden');

    // Reset all stages
    resetStages();

    // Scroll to pipeline
    $('pipeline-section').scrollIntoView({ behavior: 'smooth', block: 'start' });

    // Animate stages sequentially while waiting
    animateStage('scrape', 'running', 'Scraping content...');

    try {
        const response = await fetch('/generate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url }),
        });

        if (!response.ok) {
            const errorData = await response.json().catch(() => ({}));
            throw new Error(errorData.error || `Server error: ${response.status}`);
        }

        const data = await response.json();
        processResult(data);

    } catch (error) {
        showError(error.message || 'Failed to connect to server');
    } finally {
        isRunning = false;
        btn.disabled = false;
        btn.classList.remove('loading');
    }
}

function processResult(data) {
    const { events, result } = data;

    // Replay events to update stage UI
    if (events && events.length > 0) {
        events.forEach(event => {
            const stageMap = {
                'scrape': 'scrape',
                'caption': 'caption',
                'image_prompt': 'image_prompt',
                'image': 'image',
            };

            const stageId = stageMap[event.stage];
            if (stageId) {
                animateStage(stageId, event.status, event.message);
            }
        });
    } else {
        // No events — infer from result
        inferStageStates(result);
    }

    currentResult = result;
    showResults(result);
}

function inferStageStates(result) {
    // Scrape
    if (result.scraped_text_length > 0) {
        animateStage('scrape', 'done', `Extracted ${result.scraped_text_length} chars`);
    } else if (result.errors.length > 0) {
        animateStage('scrape', 'error', result.errors[0]);
        return;
    }

    // Caption
    if (result.caption) {
        animateStage('caption', 'done', `Caption generated (${result.caption_model})`);
    } else if (result.status === 'failed') {
        animateStage('caption', 'error', 'Caption generation failed');
        return;
    }

    // Image prompt
    if (result.image_prompt) {
        animateStage('image_prompt', 'done', `Prompt ready (${result.image_prompt_model})`);
    } else if (result.status === 'partial' || result.status === 'failed') {
        animateStage('image_prompt', 'error', 'Image prompt failed');
        return;
    }

    // Image
    if (result.image_url) {
        animateStage('image', 'done', 'Image generated!');
    } else if (result.status === 'partial') {
        animateStage('image', 'error', 'Image generation failed');
    }
}

// ── Stage Animation ───────────────────────────────────────────────────────

function resetStages() {
    ['scrape', 'caption', 'image_prompt', 'image'].forEach(stage => {
        const el = $(`stage-${stage}`);
        if (el) {
            el.className = 'stage';
            const status = $(`status-${stage}`);
            const message = $(`message-${stage}`);
            if (status) status.textContent = '';
            if (message) message.textContent = 'Waiting...';
        }
    });
}

function animateStage(stageId, status, message) {
    const stageEl = $(`stage-${stageId}`);
    const statusEl = $(`status-${stageId}`);
    const messageEl = $(`message-${stageId}`);

    if (!stageEl) return;

    // Remove all state classes
    stageEl.classList.remove('running', 'done', 'error');

    // Map status
    const stateMap = {
        'running': 'running',
        'done': 'done',
        'error': 'error',
    };

    const state = stateMap[status] || '';
    if (state) stageEl.classList.add(state);

    // Update labels
    const statusLabels = {
        'running': 'RUNNING',
        'done': '✓ DONE',
        'error': '✗ FAILED',
    };

    if (statusEl) statusEl.textContent = statusLabels[status] || '';
    if (messageEl) messageEl.textContent = message || '';
}

// ── Results Display ───────────────────────────────────────────────────────

function showResults(result) {
    const section = $('results-section');
    section.classList.remove('hidden');

    // Title and badge
    const titles = {
        'success': '🎉 Campaign Ready!',
        'partial': '⚡ Partial Results',
        'failed': '❌ Pipeline Failed',
    };
    $('results-title').textContent = titles[result.status] || 'Results';

    const badge = $('results-badge');
    badge.textContent = result.status.toUpperCase();
    badge.className = `results-badge ${result.status}`;

    // Caption
    if (result.caption) {
        $('result-caption').textContent = result.caption;
    } else {
        $('result-caption').textContent = 'Caption generation failed';
    }

    // Image prompt
    if (result.image_prompt) {
        $('result-prompt').textContent = result.image_prompt;
    } else {
        $('result-prompt').textContent = 'Image prompt was not generated';
    }

    // Image
    const imgContainer = $('result-image-container');
    if (result.image_url) {
        imgContainer.classList.remove('hidden');
        $('result-image').src = result.image_url;
        $('image-model').textContent = result.image_model || '—';
        $('download-btn').classList.remove('hidden');
    } else {
        imgContainer.classList.add('hidden');
        $('download-btn').classList.add('hidden');
    }

    // Timings
    if (result.timings && Object.keys(result.timings).length > 0) {
        const grid = $('timing-grid');
        grid.innerHTML = '';

        const stageEmoji = {
            'scrape': '🕷️',
            'caption': '🧠',
            'image_prompt': '🎨',
            'image': '🖼️',
            'total': '⏱️',
        };

        Object.entries(result.timings).forEach(([stage, time]) => {
            const item = document.createElement('div');
            item.className = 'timing-item';
            item.innerHTML = `
                <span class="timing-stage">${stageEmoji[stage] || '⚡'} ${stage}</span>
                <span class="timing-value">${time}s</span>
            `;
            grid.appendChild(item);
        });
    }

    // Errors
    const errorCard = $('error-card');
    const errorList = $('error-list');
    if (result.errors && result.errors.length > 0) {
        errorCard.classList.remove('hidden');
        errorList.innerHTML = '';
        result.errors.forEach(err => {
            const li = document.createElement('li');
            li.textContent = err;
            errorList.appendChild(li);
        });
    } else {
        errorCard.classList.add('hidden');
    }

    // Scroll to results
    setTimeout(() => {
        section.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 300);
}

function showError(message) {
    // Show in pipeline
    animateStage('scrape', 'error', message);

    // Also show results with error
    showResults({
        status: 'failed',
        caption: '',
        image_prompt: '',
        image_url: '',
        image_model: '',
        timings: {},
        errors: [message],
    });
}

// ── Actions ───────────────────────────────────────────────────────────────

function downloadImage() {
    if (!currentResult || !currentResult.image_url) return;

    const a = document.createElement('a');
    a.href = currentResult.image_url;
    a.download = `auto-marketer-campaign.png`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    showToast('Image downloaded!');
}

function copyCaption() {
    if (!currentResult || !currentResult.caption) {
        showToast('No caption to copy');
        return;
    }

    navigator.clipboard.writeText(currentResult.caption).then(() => {
        showToast('Caption copied to clipboard!');
    }).catch(() => {
        // Fallback for older browsers
        const textarea = document.createElement('textarea');
        textarea.value = currentResult.caption;
        document.body.appendChild(textarea);
        textarea.select();
        document.execCommand('copy');
        document.body.removeChild(textarea);
        showToast('Caption copied!');
    });
}

function resetPipeline() {
    currentResult = null;
    $('url-input').value = '';
    $('pipeline-section').classList.add('hidden');
    $('results-section').classList.add('hidden');
    resetStages();

    $('hero-section').scrollIntoView({ behavior: 'smooth' });
    $('url-input').focus();
}

// ── Toast ─────────────────────────────────────────────────────────────────

function showToast(message) {
    // Remove existing toasts
    document.querySelectorAll('.toast').forEach(t => t.remove());

    const toast = document.createElement('div');
    toast.className = 'toast';
    toast.textContent = message;
    document.body.appendChild(toast);

    setTimeout(() => toast.remove(), 3000);
}

// ── Keyboard Shortcut ─────────────────────────────────────────────────────

document.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !isRunning) {
        const input = $('url-input');
        if (document.activeElement === input) {
            startPipeline();
        }
    }
});

// ── Init ──────────────────────────────────────────────────────────────────

document.addEventListener('DOMContentLoaded', () => {
    initParticles();
    $('url-input').focus();
});
