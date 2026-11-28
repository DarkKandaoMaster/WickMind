"use client";

// 注册（游戏风，选学段 = 选角色卡）：见 ../login/game-auth.tsx。
import { GameAuth } from "../login/game-auth";

export default function RegisterPage() {
  return <GameAuth mode="register" />;
}
