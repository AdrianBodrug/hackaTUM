import { StrictMode, useState } from 'react';
import { createRoot } from 'react-dom/client';
import 'leaflet/dist/leaflet.css';
import './styles.css';
import { App } from './App';
import { Login } from './components/Login';
import { FEATURES } from './config/features';
import { readAccount, rememberAccount } from './data/account';

/** The app, behind the demo sign-in screen when that is switched on. */
function Root() {
  const [account, setAccount] = useState(() => (FEATURES.login ? readAccount() : null));
  const locked = FEATURES.login && !account;
  const change = (email: string | null) => {
    rememberAccount(email);
    setAccount(email);
  };
  return (
    <>
      {/* The app loads behind the sign-in screen, so it is ready the moment the screen lifts. */}
      <div className="gate" inert={locked}>
        <App account={account} onSignOut={FEATURES.login ? () => change(null) : undefined} />
      </div>
      {locked && <Login onSignIn={change} />}
    </>
  );
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
