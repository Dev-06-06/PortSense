import { useCallback } from "react";
import { googleLogin } from "../axios/api";
import { useAuth } from "./useAuth";
import { useNavigate } from "react-router-dom";

// Initialize and handle Google Sign-In credential responses using cookie auth.
export function useGoogleAuth(redirectTo = "/dashboard") {
  const { login } = useAuth();
  const navigate = useNavigate();

  // Exchange the Google ID token via cookie-backed /api/auth/google and hydrate AuthContext.
  const handleCredentialResponse = useCallback(
    async (response) => {
      try {
        const data = await googleLogin(response.credential);
        await login(data?.user);
        navigate(redirectTo, { replace: true });
      } catch (err) {
        console.error("Google login failed:", err.message);
        alert(
          "Google sign-in was blocked by your browser. " +
            "Please try email login or disable your browser shields for this site.",
        );
        return err.message;
      }
    },
    [login, navigate, redirectTo],
  );

  const initGoogleButton = useCallback(
    (buttonElementId) => {
      const render = () => {
        if (!window.google) return;
        window.google.accounts.id.initialize({
          client_id: import.meta.env.VITE_GOOGLE_CLIENT_ID,
          callback: handleCredentialResponse,
          itp_support: true,
        });
        const el = document.getElementById(buttonElementId);
        if (!el) return;
        window.google.accounts.id.renderButton(el, {
          theme: "filled_black",
          size: "large",
          width: 400,
          text: "continue_with",
          shape: "rectangular",
        });
      };

      if (window.google) {
        render();
      } else {
        const script = document.querySelector(
          'script[src*="accounts.google.com/gsi/client"]',
        );
        if (script) {
          script.addEventListener("load", render);
        }
      }
    },
    [handleCredentialResponse],
  );

  return { initGoogleButton };
}
