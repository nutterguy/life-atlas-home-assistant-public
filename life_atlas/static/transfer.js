(() => {
  const message = typeof toast === 'function' ? toast : notify;
  const button = document.getElementById('interchange');
  button.addEventListener('click', async () => {
    if (document.getElementById('restore')) {
      // Stream the HA download directly to disk, even on a phone.
      downloadFromApi('api/interchange');
      return;
    }
    button.disabled = true;
    try {
      const response = await fetch('api/interchange', {cache: 'no-store'});
      if (!response.ok) throw new Error('Transfer failed');
      const {path} = await response.json();
      if (!path) throw new Error('Missing archive path');
      message('Transfer saved in data/backups: ' + path.split(/[\\/]/).pop());
    } catch {
      message('Transfer failed. Check free space and linked media.');
    } finally {
      button.disabled = false;
    }
  });
})();
