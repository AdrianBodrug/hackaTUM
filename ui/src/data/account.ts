// The demo sign-in. There is no real authentication: any email and password are accepted, nothing is
// sent anywhere, and the password is never kept. Only the email is remembered for this browser tab,
// so that a reload during a demo does not ask again.

const KEY = 'wheelmap-demo-account';

export function readAccount(): string | null {
  try {
    return sessionStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function rememberAccount(email: string | null): void {
  try {
    if (email) sessionStorage.setItem(KEY, email);
    else sessionStorage.removeItem(KEY);
  } catch {
    // Without storage the sign-in simply lasts until the next reload.
  }
}
