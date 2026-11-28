"use client";

// 登录（游戏风）：见 ./game-auth.tsx。原方格纸版 components/auth-form.tsx 留着不用。
import { GameAuth } from "./game-auth";

export default function LoginPage() {
  return <GameAuth mode="login" />;
}
