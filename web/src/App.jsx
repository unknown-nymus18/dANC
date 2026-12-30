import { Component, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, useTransition } from "react";
import { api, login as currentLogin, setLogin } from "./api.js";
import { AppContext, useApp, VisitContext } from "./context.js";
import { Arrive } from "./place.jsx";
import IdleLogout from "./components/IdleLogout.jsx";
import BookPage from "./pages/BookPage.jsx";
import ListPage from "./pages/ListPage.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import MotherLoginPage from "./pages/MotherLoginPage.jsx";
import MotherPage from "./pages/MotherPage.jsx";
import MothersPage from "./pages/MothersPage.jsx";
import NewPasswordPage from "./pages/NewPasswordPage.jsx";
import PregnancyPage from "./pages/PregnancyPage.jsx";
import StaffPage from "./pages/StaffPage.jsx";
import VisitPage from "./pages/VisitPage.jsx";
import VisitsPage from "./pages/VisitsPage.jsx";

// The part of the address after # says which page is open
const ROUTES = [
  [/^\/mothers$/, MothersPage],
  [/^\/mothers\/(\d+)$/, MotherPage],
  [/^\/pregnancies\/(\d+)$/, PregnancyPage],
  [/^\/visits$/, VisitsPage],
  [/^\/visits\/(\d+)$/, VisitPage],
  [/^\/staff$/, StaffPage],
  [/^\/lists\/([a-z-]+)$/, ListPage],
];

let visits = 0;
const newVisit = () => ({ no: ++visits, address: location.hash, login: currentLogin, cache: new Map() });

export default function App() {
  const [visit, setVisit] = useState(newVisit);
  const [loading, startLoading] = useTransition(); // keeps the page on screen until the next one has loaded
  const [dialog, setDialog] = useState(null);
  const [message, setMessage] = useState(null);
  const lastAddress = useRef(null);

  const app = useMemo(() => {
    const notify = (text, bad = false) => setMessage({ text, bad });
    const refresh = () => {
      setDialog(null);
      startLoading(() => setVisit(newVisit()));
    };
    return {
      notify,
      refresh,
      /** Open another page, or load this one again. */
      go: (address) => {
        if (location.hash === address) refresh();
        else location.hash = address;
      },
      openDialog: (title, content) => setDialog({ no: ++visits, title, content }),
      closeDialog: () => setDialog(null),
      /** Run something that may fail, and say so when it does. */
      attempt: async (action) => {
        try {
          await action();
        } catch (error) {
          notify(error.message, true);
        }
      },
    };
  }, [startLoading]);

  useEffect(() => {
    const ended = () => {
      app.notify("Your login has ended. Log in again.", true);
      app.refresh();
    };
    addEventListener("hashchange", app.refresh);
    document.addEventListener("login-ended", ended);
    return () => {
      removeEventListener("hashchange", app.refresh);
      document.removeEventListener("login-ended", ended);
    };
  }, [app]);

  return (
    <AppContext value={app}>
      <header>
        <a className="brand" href="#/">Digital Antenatal</a>
        <Nav />
      </header>
      <main id="main" aria-busy={loading || undefined}>
        <Suspense>
          <VisitContext key={visit.no} value={visit}>
            <PageErrors>
              <Page visit={visit} />
            </PageErrors>
            <Arrive address={visit.address} last={lastAddress} />
          </VisitContext>
        </Suspense>
      </main>
      <IdleLogout />
      <Dialog dialog={dialog} onClose={app.closeDialog} />
      <Notice message={message} />
    </AppContext>
  );
}

function Page({ visit: { address, login } }) {
  const [path, query] = (address.slice(1) || "/").split("?");
  if (!login) return path === "/mother-login" ? <MotherLoginPage /> : path === "/new-password" ? <NewPasswordPage /> : <LoginPage />;
  if (login.kind === "mother") return <BookPage login={login} id={path.match(/^\/me\/(\d+)$/)?.[1]} />;
  const [pattern, Found] = ROUTES.find(([p]) => p.test(path)) || [/^/, MothersPage];
  return <Found id={path.match(pattern)[1]} query={new URLSearchParams(query)} />;
}

/** Shows what went wrong in place of a page that could not be loaded. */
class PageErrors extends Component {
  static contextType = AppContext;
  state = { error: null };

  static getDerivedStateFromError(error) {
    return { error };
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <section className="card">
        <h1>This page could not be opened</h1>
        <p className="error box">{this.state.error.message}</p>
        <button type="button" onClick={this.context.refresh}>Try again</button>
      </section>
    );
  }
}

const watchLogin = (changed) => {
  document.addEventListener("login-changed", changed);
  return () => document.removeEventListener("login-changed", changed);
};

function Nav() {
  const app = useApp();
  const login = useSyncExternalStore(watchLogin, () => currentLogin);
  if (!login) return <nav id="nav" />;

  const logout = async () => {
    try {
      await api("POST", login.kind === "mother" ? "mother/logout" : "logout");
    } catch (error) {
      if (currentLogin) return app.notify(`Not logged out: ${error.message}`, true);
    }
    setLogin(null);
    app.go(login.kind === "mother" ? "#/mother-login" : "#/login");
  };

  return (
    <nav id="nav">
      {login.kind === "staff" && (
        <>
          <a href="#/mothers">Mothers</a>
          <a href="#/visits">Visits</a>
          <a href="#/lists/facilities">Lists</a>
          {login.managesStaff && <a href="#/staff">Staff</a>}
        </>
      )}
      <span className="who">{[login.name, login.facilityName].filter(Boolean).join(", ")}</span>
      <button type="button" className="plain" onClick={logout}>Log out</button>
    </nav>
  );
}

function Dialog({ dialog, onClose }) {
  const box = useRef(null);
  useLayoutEffect(() => {
    if (dialog && !box.current.open) box.current.showModal();
    else if (!dialog && box.current.open) box.current.close();
  }, [dialog]);
  return (
    // The browser reports a closed dialog a little later. By then the next one can be open already.
    <dialog id="dialog" ref={box} onClose={() => box.current.open || onClose()}>
      {dialog && (
        <div key={dialog.no}>
          <h2>{dialog.title}</h2>
          {dialog.content}
        </div>
      )}
    </dialog>
  );
}

function Notice({ message }) {
  const [gone, setGone] = useState(null);
  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(() => setGone(message), message.bad ? 9000 : 3000);
    return () => clearTimeout(timer);
  }, [message]);
  return <div id="notice" role="status" className={message?.bad ? "bad" : ""} hidden={!message || gone === message}>{message?.text}</div>;
}
