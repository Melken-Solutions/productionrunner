// Recognize existing remembered sign-in details from before the public page existed.
// This selects the sign-in page only; it does not authenticate anyone.
(() => {
  try {
    const saved=JSON.parse(localStorage.getItem('productionrunner.sign-in-preferences'));
    if(saved && typeof saved.tenant==='string' && typeof saved.username==='string') {
      location.replace('/login');
    }
  } catch (_) { /* Storage unavailable: the prominent Sign in link still works. */ }
})();
