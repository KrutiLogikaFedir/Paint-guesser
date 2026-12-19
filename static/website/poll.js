(() => {
    const poll = document.getElementById('modifier-poll');
    if (!poll) return;

    const endTime = Date.parse(poll.dataset.endsAt);
    const timer = document.getElementById('poll-timer');
    const stateUrl = poll.dataset.stateUrl;
    let refreshing = false;

    function updateTimer() {
        const seconds = Math.max(0, Math.ceil((endTime - Date.now()) / 1000));
        timer.textContent = `00:${String(seconds).padStart(2, '0')}`;
    }

    async function refreshPoll() {
        if (refreshing) return;
        refreshing = true;
        try {
            const response = await fetch(stateUrl, { cache: 'no-store' });
            if (!response.ok) throw new Error('Could not refresh the modifier poll.');
            const state = await response.json();
            if (!state.poll_open) {
                window.location.reload();
                return;
            }

            document.getElementById('poll-count').textContent =
                `${state.poll_vote_count} / ${state.poll_total} voted`;
            for (const [modifier, count] of Object.entries(state.poll_counts)) {
                const label = document.querySelector(`[data-count-for="${modifier}"]`);
                if (label) label.textContent = `${count} vote${count === 1 ? '' : 's'}`;
            }
        } catch (error) {
            document.getElementById('poll-status').textContent = error.message;
        } finally {
            refreshing = false;
        }
    }

    updateTimer();
    refreshPoll();
    window.setInterval(updateTimer, 250);
    window.setInterval(refreshPoll, 700);
})();
