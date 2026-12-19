(() => {
    const screen = document.getElementById('lobby-screen');
    const players = document.getElementById('waiting-players');
    if (!screen || !players) return;

    async function refreshLobby() {
        try {
            const response = await fetch(screen.dataset.stateUrl, { cache: 'no-store' });
            if (!response.ok) throw new Error('Could not refresh the lobby.');
            const state = await response.json();
            if (state.game_started) {
                window.location.reload();
                return;
            }

            players.replaceChildren();
            for (const name of state.members) {
                const item = document.createElement('li');
                item.textContent = name;
                players.append(item);
            }
            const startForm = document.getElementById('start-game-form');
            const startButton = document.getElementById('start-game-button');
            const startHint = document.getElementById('start-game-hint');
            const isHost = state.is_host === true;
            if (startForm) startForm.hidden = !isHost;
            if (startButton) startButton.disabled = !isHost || state.members.length < 2;
            if (startHint) {
                startHint.textContent = !isHost
                    ? 'Waiting for the host to start the game.'
                    : state.members.length < 2
                        ? 'At least two players are needed to start.'
                        : 'Only the host can start the game.';
            }
        } catch (error) {
            const message = document.getElementById('lobby-refresh-error');
            if (message) message.textContent = error.message;
        }
    }

    window.setInterval(refreshLobby, 1200);
})();
