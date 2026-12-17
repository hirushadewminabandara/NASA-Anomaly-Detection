"use client";

/**
 * Header session bar (Phase 2 Option C, D5/D6): shows the signed-in user +
 * roles with a logout button, or a login link that starts the OIDC redirect
 * (BFF /api/v1/auth/login -> IdP). The session is fetched from the BFF
 * session endpoint; a 401 renders the logged-out state (never a silent
 * pass). Every state is visible - no silent failures.
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Box, Button, CircularProgress, Typography } from "@mui/material";
import { fetchSession, loginUrl, logout } from "../lib/api";

export default function AuthBar() {
  const queryClient = useQueryClient();
  const sessionQuery = useQuery({
    queryKey: ["session"],
    queryFn: fetchSession,
  });

  if (sessionQuery.isPending) {
    return (
      <Box display="flex" alignItems="center" data-testid="auth-loading">
        {/* Sole content of the loading state, so it carries an accessible
            name rather than being hidden (axe aria-progressbar-name; Tract 3). */}
        <CircularProgress size={16} aria-label="Loading session" />
      </Box>
    );
  }

  const session = sessionQuery.data;
  if (!session) {
    return (
      <Box
        display="flex"
        alignItems="center"
        gap={1}
        data-testid="auth-logged-out"
      >
        <Typography variant="body2" color="text.secondary">
          Not signed in
        </Typography>
        <Button
          component="a"
          href={loginUrl()}
          color="primary"
          size="small"
          variant="outlined"
          data-testid="login-button"
        >
          Log in
        </Button>
      </Box>
    );
  }

  return (
    <Box
      display="flex"
      alignItems="center"
      gap={1.5}
      data-testid="auth-logged-in"
    >
      <Typography variant="body2" data-testid="auth-user">
        {session.name ?? session.subject}
      </Typography>
      <Typography
        variant="caption"
        color="text.secondary"
        data-testid="auth-roles"
      >
        {session.roles.join(", ")}
      </Typography>
      <Button
        color="secondary"
        size="small"
        variant="outlined"
        data-testid="logout-button"
        onClick={async () => {
          await logout();
          void queryClient.invalidateQueries({ queryKey: ["session"] });
        }}
      >
        Log out
      </Button>
    </Box>
  );
}