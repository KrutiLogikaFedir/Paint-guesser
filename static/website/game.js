(() => {
    const screen = document.getElementById('lobby-screen');
    const canvas = document.getElementById('whiteboard');
    if (!screen || !canvas) return;

    const context = canvas.getContext('2d', { willReadFrequently: true });
    const stateUrl = screen.dataset.stateUrl;
    const isDrawer = screen.dataset.isDrawer === 'true';
    const memberId = Number(screen.dataset.memberId);
    const csrfInput = document.querySelector('#csrf-token-source [name=csrfmiddlewaretoken]');
    const csrfToken = csrfInput ? csrfInput.value : '';
    const colors = [...document.querySelectorAll('.color-button')];
    const tools = [...document.querySelectorAll('.tool-button')];
    const guessForm = document.getElementById('guess-form');
    const guessFeed = document.getElementById('guess-feed');
    const gameStatus = document.getElementById('game-status');
    const guessFeedback = document.getElementById('guess-feedback');
    const brushSize = document.getElementById('brush-size');
    let activeModifier = Number(screen.dataset.modifier || '1');
    let selectedColor = screen.dataset.paintlockColor || '#000000';
    let selectedTool = 'pencil';
    let cursor = 0;
    let pointerStart = null;
    let currentPoints = [];
    let polling = false;
    let initialized = false;
    let roundFinished = screen.dataset.initialRoundFinished === 'true';
    let roundDeadline = null;
    const roundNumber = Number(screen.dataset.roundNumber);
    const roundTimer = document.getElementById('round-timer');

    context.fillStyle = '#ffffff';
    context.fillRect(0, 0, canvas.width, canvas.height);

    function pointFromEvent(event) {
        const bounds = canvas.getBoundingClientRect();
        return [
            Math.max(0, Math.min(canvas.width, (event.clientX - bounds.left) * canvas.width / bounds.width)),
            Math.max(0, Math.min(canvas.height, (event.clientY - bounds.top) * canvas.height / bounds.height)),
        ];
    }

    function actionSize() {
        if (selectedTool === 'eraser') return 30;
        return brushSize ? Number(brushSize.value) : 8;
    }

    function renderPath(action) {
        if (isDrawer && activeModifier === 2) return;
        const points = action.points;
        if (!points.length) return;
        context.beginPath();
        context.lineCap = 'round';
        context.lineJoin = 'round';
        context.lineWidth = action.size;
        context.strokeStyle = action.tool === 'eraser' ? '#ffffff' : action.color;
        context.fillStyle = action.color;
        if (action.tool === 'rectangle') {
            const [start, end] = [points[0], points[points.length - 1]];
            const width = Math.max(Math.abs(end[0] - start[0]), Math.abs(end[1] - start[1]));
            const left = end[0] < start[0] ? start[0] - width : start[0];
            const top = end[1] < start[1] ? start[1] - width : start[1];
            context.fillRect(left, top, width, width);
        } else if (action.tool === 'circle') {
            const [start, end] = [points[0], points[points.length - 1]];
            const centerX = (start[0] + end[0]) / 2;
            const centerY = (start[1] + end[1]) / 2;
            const radius = Math.max(Math.abs(end[0] - start[0]), Math.abs(end[1] - start[1])) / 2;
            context.beginPath();
            context.arc(centerX, centerY, radius, 0, Math.PI * 2);
            context.fill();
        } else if (action.tool === 'fill') {
            floodFill(points[0], action.color);
        } else {
            if (points.length === 1) {
                context.arc(points[0][0], points[0][1], action.size / 2, 0, Math.PI * 2);
                context.fill();
            } else {
                context.moveTo(points[0][0], points[0][1]);
                for (const point of points.slice(1)) context.lineTo(point[0], point[1]);
                context.stroke();
            }
        }
    }

    function floodFill(point, color) {
        const x = Math.floor(point[0]);
        const y = Math.floor(point[1]);
        const image = context.getImageData(0, 0, canvas.width, canvas.height);
        const pixels = image.data;
        const width = canvas.width;
        const height = canvas.height;
        const start = (y * width + x) * 4;
        const target = [pixels[start], pixels[start + 1], pixels[start + 2], pixels[start + 3]];
        const replacement = [
            parseInt(color.slice(1, 3), 16),
            parseInt(color.slice(3, 5), 16),
            parseInt(color.slice(5, 7), 16),
            255,
        ];
        if (target.every((value, index) => value === replacement[index])) return;

        const queue = new Int32Array(width * height);
        const visited = new Uint8Array(width * height);
        let head = 0;
        let tail = 0;
        const first = y * width + x;
        queue[tail++] = first;
        visited[first] = 1;
        while (head < tail) {
            const index = queue[head++];
            const pixel = index * 4;
            if (
                Math.abs(pixels[pixel] - target[0]) > 28
                || Math.abs(pixels[pixel + 1] - target[1]) > 28
                || Math.abs(pixels[pixel + 2] - target[2]) > 28
                || Math.abs(pixels[pixel + 3] - target[3]) > 28
            ) continue;

            pixels[pixel] = replacement[0];
            pixels[pixel + 1] = replacement[1];
            pixels[pixel + 2] = replacement[2];
            pixels[pixel + 3] = replacement[3];
            const px = index % width;
            const py = Math.floor(index / width);
            const neighbors = [];
            if (px > 0) neighbors.push(index - 1);
            if (px < width - 1) neighbors.push(index + 1);
            if (py > 0) neighbors.push(index - width);
            if (py < height - 1) neighbors.push(index + width);
            for (const neighbor of neighbors) {
                if (!visited[neighbor]) {
                    visited[neighbor] = 1;
                    queue[tail++] = neighbor;
                }
            }
        }
        context.putImageData(image, 0, 0);
    }

    async function postDrawing(points, tool = selectedTool, color = selectedColor, size = actionSize()) {
        const action = {
            tool,
            color,
            size,
            points,
        };
        try {
            const response = await fetch(screen.dataset.drawUrl, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
                body: JSON.stringify(action),
            });
            if (!response.ok) {
                const result = await response.json();
                throw new Error(result.error || 'Could not save your drawing.');
            }
        } catch (error) {
            if (gameStatus) gameStatus.textContent = error.message;
        }
    }

    if (isDrawer && !roundFinished) {
        for (const button of tools) {
            button.addEventListener('click', () => {
                selectedTool = button.dataset.tool;
                for (const item of tools) {
                    const selected = item === button;
                    item.classList.toggle('is-selected', selected);
                    item.setAttribute('aria-pressed', String(selected));
                }
                canvas.classList.toggle('fill-cursor', selectedTool === 'fill');
            });
        }

        for (const button of colors) {
            button.addEventListener('click', () => {
                if (activeModifier === 4) return;
                selectedColor = button.dataset.color;
                for (const item of colors) {
                    const selected = item === button;
                    item.classList.toggle('is-selected', selected);
                    item.setAttribute('aria-pressed', String(selected));
                }
            });
        }

        if (brushSize) {
            brushSize.addEventListener('input', () => {
                document.getElementById('brush-size-value').value = brushSize.value;
            });
        }

        canvas.addEventListener('pointerdown', (event) => {
            if (roundFinished) return;
            event.preventDefault();
            canvas.setPointerCapture(event.pointerId);
            pointerStart = pointFromEvent(event);
            currentPoints = [pointerStart];
            if (selectedTool === 'fill') {
                renderPath({ tool: selectedTool, color: selectedColor, size: actionSize(), points: currentPoints });
                postDrawing(currentPoints);
                pointerStart = null;
            } else if (selectedTool === 'pencil' || selectedTool === 'eraser') {
                renderPath({ tool: selectedTool, color: selectedColor, size: actionSize(), points: currentPoints });
            }
        });

        canvas.addEventListener('pointermove', (event) => {
            if (!pointerStart || (selectedTool !== 'pencil' && selectedTool !== 'eraser')) return;
            const point = pointFromEvent(event);
            currentPoints.push(point);
            renderPath({
                tool: selectedTool,
                color: selectedColor,
                size: actionSize(),
                points: [currentPoints[currentPoints.length - 2], point],
            });
        });

        function finishStroke(event) {
            if (!pointerStart) return;
            if (selectedTool === 'rectangle' || selectedTool === 'circle') {
                currentPoints.push(pointFromEvent(event));
                renderPath({ tool: selectedTool, color: selectedColor, size: actionSize(), points: currentPoints });
            }
            if (selectedTool !== 'fill') postDrawing(currentPoints);
            pointerStart = null;
            currentPoints = [];
        }

        canvas.addEventListener('pointerup', finishStroke);
        canvas.addEventListener('pointercancel', finishStroke);
    }

    function renderGuesses(guesses) {
        if (!guessFeed) return;
        guessFeed.replaceChildren();
        for (const guess of guesses) {
            const item = document.createElement('li');
            item.classList.toggle('correct-guess', guess.is_correct);
            const name = document.createElement('strong');
            name.textContent = guess.member__name;
            const text = document.createElement('span');
            text.textContent = guess.is_correct
                ? ` guessed correctly (+${guess.points_awarded} points)!`
                : ` guessed: ${guess.text}`;
            item.append(name, text);
            guessFeed.append(item);
        }
    }

    function renderScores(scores) {
        const scoreList = document.getElementById('score-list');
        if (!scoreList) return;
        scoreList.replaceChildren();
        for (const score of scores) {
            const item = document.createElement('li');
            const name = document.createElement('span');
            name.textContent = score.name;
            const points = document.createElement('strong');
            points.textContent = score.points;
            item.append(name, points);
            scoreList.append(item);
        }
    }

    function showRoundFinished(state) {
        roundFinished = true;
        const prompt = document.querySelector('.game-prompt');
        if (prompt && state.word) {
            prompt.replaceChildren(document.createTextNode('The word was '));
            const word = document.createElement('span');
            word.className = 'secret-word';
            word.textContent = state.word;
            prompt.append(word, document.createTextNode('.'));
        }
        if (gameStatus) {
            const count = state.correct_count;
            const correctSummary = `${count} player${count === 1 ? '' : 's'} guessed correctly.`;
            gameStatus.textContent = `Round over! The word was ${state.word}. ${correctSummary}`;
        }
        if (guessForm) guessForm.hidden = true;
        for (const button of tools) button.disabled = true;
        for (const button of colors) button.disabled = true;
        if (canvas) canvas.classList.add('board-finished');
        if (roundTimer) roundTimer.textContent = '00:00';
    }

    function updateGuessStatus(state) {
        if (!guessForm || !state.has_guessed_correctly) return;
        const input = document.getElementById('guess-input');
        const button = guessForm.querySelector('button');
        input.disabled = true;
        button.disabled = true;
        input.placeholder = 'Correct! Waiting for the round to end.';
        if (guessFeedback) {
            guessFeedback.textContent = `Correct! You earned ${state.correct_points} points. Wait while everyone else guesses.`;
            guessFeedback.classList.add('is-correct');
        }
    }

    function updateTimer() {
        if (!roundTimer || !roundDeadline || roundFinished) return;
        const seconds = Math.max(0, Math.ceil((roundDeadline - Date.now()) / 1000));
        const minutes = Math.floor(seconds / 60);
        roundTimer.textContent = `${String(minutes).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;
        roundTimer.classList.toggle('timer-warning', seconds <= 15);
    }

    async function refreshState() {
        if (polling) return;
        polling = true;
        try {
            const response = await fetch(`${stateUrl}?after=${cursor}`, { cache: 'no-store' });
            if (!response.ok) throw new Error('Could not refresh the game.');
            const state = await response.json();
            if (!state.game_started || state.poll_open) {
                window.location.reload();
                return;
            }
            if (state.finished || state.round_number !== roundNumber) {
                window.location.reload();
                return;
            }
            roundDeadline = state.round_deadline ? Date.parse(state.round_deadline) : null;
            activeModifier = state.modifier;
            for (const action of state.actions) {
                cursor = action.id;
                if (initialized && action.member_id === memberId) continue;
                renderPath(action.payload);
            }
            initialized = true;
            const count = document.getElementById('player-count');
            if (count) count.textContent = `Players: ${state.members.length}`;
            renderGuesses(state.guesses);
            renderScores(state.scores);
            updateGuessStatus(state);
            if (state.round_finished) {
                if (!roundFinished) showRoundFinished(state);
                else if (roundTimer) roundTimer.textContent = '00:00';
            } else {
                updateTimer();
            }
        } catch (error) {
            if (gameStatus && !roundFinished) gameStatus.textContent = error.message;
        } finally {
            polling = false;
        }
    }

    if (guessForm) {
        guessForm.addEventListener('submit', async (event) => {
            event.preventDefault();
            const input = document.getElementById('guess-input');
            const guess = input.value.trim();
            if (!guess) return;
            try {
                const response = await fetch(screen.dataset.guessUrl, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
                    body: JSON.stringify({ guess }),
                });
                const result = await response.json();
                if (!response.ok) throw new Error(result.error || 'Could not submit your guess.');
                if (guessFeedback) {
                    guessFeedback.textContent = result.correct
                        ? `Correct! You earned ${result.points} points. Wait while everyone else guesses.`
                        : 'Not quite — try another guess.';
                    guessFeedback.classList.toggle('is-correct', result.correct);
                }
                input.value = '';
                if (!result.correct) input.focus();
                await refreshState();
            } catch (error) {
                if (guessFeedback) guessFeedback.textContent = error.message;
            }
        });
    }

    refreshState();
    window.setInterval(refreshState, 700);
    window.setInterval(updateTimer, 200);

    if (isDrawer && activeModifier === 3) {
        window.setInterval(() => {
            if (roundFinished || !colors.length) return;
            const colorButton = colors[Math.floor(Math.random() * colors.length)];
            selectedColor = colorButton.dataset.color;
            for (const button of colors) {
                const selected = button === colorButton;
                button.classList.toggle('is-selected', selected);
                button.setAttribute('aria-pressed', String(selected));
            }
        }, 5000);
    }
})();
