"use client";

import React, { useEffect, useState } from "react";
import {
  ShoppingBag,
  Send,
  Sparkles,
  MapPin,
  ShieldCheck,
  Clock,
  Star,
  Plus,
  Minus,
  Trash2,
  CheckCircle2,
  AlertTriangle,
  Mic,
} from "lucide-react";

const API_URL =
  process.env.NEXT_PUBLIC_API_URL ||
  (typeof window !== "undefined" && window.location.hostname === "localhost"
    ? "http://localhost:8000"
    : "");

interface DishResult {
  dish_id: string;
  dish_name: string;
  restaurant_id: string;
  restaurant_name: string;
  price_rupees: number;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  rating: number;
  eta_minutes: number;
}

interface CartItem {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price_rupees: number;
  line_total_rupees: number;
}

interface CartState {
  restaurant?: { id: string; name: string; city: string } | null;
  items: CartItem[];
  subtotal_paise: number;
  delivery_fee_paise: number;
  taxes_paise: number;
  total_rupees: number;
  budget_paise?: number | null;
  eta_minutes: number;
  warnings: string[];
}

interface ChatMsg {
  role: "user" | "assistant";
  content: string;
  recommendations?: DishResult[];
  tool_traces?: { tool: string }[];
  confirmation_id?: string;
  order?: { order_id: string; status: string; total_rupees: number; eta_minutes: number };
}

const SUGGESTIONS = [
  "Something spicy under ₹300",
  "300 ke andar kuch spicy veg suggest karo",
  "Jain dinner delivered in 25 minutes",
  "Make it two",
  "Order it",
];

export default function HomePage() {
  const [token, setToken] = useState<string>("");
  const [city, setCity] = useState<string>("Bengaluru");
  const [diet, setDiet] = useState<string>("veg");
  const [allergens, setAllergens] = useState<string[]>(["peanuts"]);
  const [budget, setBudget] = useState<number>(500);

  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [input, setInput] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);
  const [cart, setCart] = useState<CartState | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [authModal, setAuthModal] = useState<"login" | "signup" | null>(null);
  const [authName, setAuthName] = useState<string>("");
  const [authEmail, setAuthEmail] = useState<string>("");
  const [authPassword, setAuthPassword] = useState<string>("");
  const [loggedInUser, setLoggedInUser] = useState<string | null>(null);
  const [groupLink, setGroupLink] = useState<string | null>(null);

  const initSession = async (c = city, d = diet, a = allergens, b = budget) => {
    try {
      const res = await fetch(`${API_URL}/api/eval/token`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ city: c, diet: d, allergens: a, budget: b }),
      });
      if (!res.ok) return;
      const data = await res.json();
      setToken(data.token);
      setConversationId(null);
      setMessages([
        {
          role: "assistant",
          content: `Hi! I'm Genie, your Twiggy food assistant in ${c}. Your ${d} diet${a.length ? ` and ${a.join(", ")} allergy` : ""} guardrails are active.`,
        },
      ]);
      refreshCart(data.token);
    } catch {
      setErrorMsg("Backend not reachable. Start FastAPI on port 8000.");
    }
  };

  useEffect(() => {
    initSession();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const refreshCart = async (tok = token) => {
    if (!tok) return;
    const res = await fetch(`${API_URL}/api/cart`, {
      headers: { Authorization: `Bearer ${tok}` },
    });
    if (res.ok) {
      setCart(await res.json());
    }
  };

  const sendMessage = async (text: string) => {
    if (!text.trim() || !token || loading) return;
    setErrorMsg(null);
    const userMsg: ChatMsg = { role: "user", content: text };
    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);
    try {
      const res = await fetch(`${API_URL}/api/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ message: text, conversation_id: conversationId }),
      });
      const data = await res.json();
      if (!res.ok) {
        setErrorMsg(data.detail || "Genie could not process that request.");
        return;
      }
      if (data.conversation_id) setConversationId(data.conversation_id);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: data.reply || "Done.",
          recommendations: data.recommendations,
          tool_traces: data.tool_traces,
          confirmation_id: data.confirmation_id,
          order: data.order,
        },
      ]);
      // G3: Live SSE order tracking when an order is placed
      if (data.order?.order_id) {
        const es = new EventSource(`${API_URL}/api/orders/${data.order.order_id}/events`);
        es.addEventListener("status", (ev) => {
          const updated = JSON.parse((ev as MessageEvent).data);
          setMessages((prev) =>
            prev.map((m) =>
              m.order?.order_id === updated.order_id ? { ...m, order: updated } : m
            )
          );
          if (updated.status === "DELIVERED" || updated.status === "CANCELLED") {
            es.close();
          }
        });
      }
      // Voice speech-out if supported
      if (typeof window !== "undefined" && "speechSynthesis" in window && data.reply) {
        window.speechSynthesis.cancel();
        window.speechSynthesis.speak(new SpeechSynthesisUtterance(data.reply.slice(0, 180)));
      }
      await refreshCart();
    } catch {
      setErrorMsg("Failed to reach Genie.");
    } finally {
      setLoading(false);
    }
  };

  const addToCart = async (dishId: string) => {
    if (!token) return;
    setErrorMsg(null);
    const res = await fetch(`${API_URL}/api/cart/items`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ dish_id: dishId, quantity: 1 }),
    });
    const data = await res.json();
    if (!res.ok) {
      setErrorMsg(data.detail?.message || "Could not add item");
      return;
    }
    setCart(data);
  };

  const updateQty = async (dishId: string, qty: number) => {
    if (!token) return;
    if (qty <= 0) {
      await fetch(`${API_URL}/api/cart/items/${dishId}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      });
    } else {
      const res = await fetch(`${API_URL}/api/cart/items/${dishId}`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ quantity: qty }),
      });
      if (!res.ok) {
        const err = await res.json();
        setErrorMsg(err.detail?.message || "Could not update quantity");
        return;
      }
    }
    await refreshCart();
  };

  return (
    <div className="min-h-screen flex flex-col lg:flex-row bg-[#FFFBF5]">
      {/* Left Sidebar */}
      <aside className="w-full lg:w-72 border-b lg:border-b-0 lg:border-r border-orange-100 bg-white p-5 flex flex-col gap-5">
        <div className="flex items-center gap-2">
          <div className="w-9 h-9 rounded-xl bg-orange-500 text-white flex items-center justify-center font-bold">
            T
          </div>
          <div>
            <h1 className="font-bold text-lg leading-tight">Twiggy</h1>
            <p className="text-xs text-stone-500">Genie AI Commerce</p>
          </div>
        </div>

        <button
          onClick={() => initSession(city, diet, allergens, budget)}
          className="w-full py-2.5 px-4 rounded-xl bg-orange-500 hover:bg-orange-600 text-white font-medium text-sm transition"
        >
          + New Chat Session
        </button>

        <div className="flex gap-2 text-xs">
          {loggedInUser ? (
            <div className="w-full flex items-center justify-between bg-orange-50 border border-orange-200 rounded-lg px-3 py-2">
              <span className="font-medium text-orange-900 truncate">{loggedInUser}</span>
              <button
                onClick={() => {
                  setLoggedInUser(null);
                  initSession(city, diet, allergens, budget);
                }}
                className="text-orange-700 hover:underline ml-2"
              >
                Logout
              </button>
            </div>
          ) : (
            <>
              <button
                onClick={() => setAuthModal("login")}
                className="flex-1 py-2 rounded-lg border border-stone-200 hover:bg-stone-50 font-medium"
              >
                Log In
              </button>
              <button
                onClick={() => setAuthModal("signup")}
                className="flex-1 py-2 rounded-lg bg-stone-900 text-white hover:bg-stone-800 font-medium"
              >
                Sign Up
              </button>
            </>
          )}
        </div>

        <button
          onClick={async () => {
            if (!token) return;
            const friend = window.prompt("Enter friend's username/email to invite (optional):") || "";
            const res = await fetch(`${API_URL}/api/group-orders`, {
              method: "POST",
              headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
              body: JSON.stringify({ title: "Group Order", invited_usernames: friend ? [friend] : [] }),
            });
            if (res.ok) {
              const d = await res.json();
              setGroupLink(`${window.location.origin}/?group=${d.invite_token}`);
            }
          }}
          className="w-full py-2 px-3 rounded-xl border border-orange-200 bg-orange-50 hover:bg-orange-100 text-orange-800 font-medium text-xs transition"
        >
          + Start Group Order
        </button>
        {groupLink && (
          <div className="text-[11px] bg-stone-50 border border-stone-200 rounded-lg p-2 break-all">
            Share link: <span className="font-mono text-orange-700">{groupLink}</span>
          </div>
        )}

        <div className="space-y-3 text-sm">
          <div>
            <label className="text-xs font-medium text-stone-500 flex items-center gap-1 mb-1">
              <MapPin className="w-3.5 h-3.5 text-orange-500" /> City
            </label>
            <select
              value={city}
              onChange={(e) => {
                setCity(e.target.value);
                initSession(e.target.value, diet, allergens, budget);
              }}
              className="w-full rounded-lg border border-stone-200 px-3 py-2 bg-stone-50"
            >
              {["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"].map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="text-xs font-medium text-stone-500 flex items-center gap-1 mb-1">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" /> Dietary Guardrail
            </label>
            <select
              value={diet}
              onChange={(e) => {
                setDiet(e.target.value);
                initSession(city, e.target.value, allergens, budget);
              }}
              className="w-full rounded-lg border border-stone-200 px-3 py-2 bg-stone-50"
            >
              <option value="veg">Veg</option>
              <option value="jain">Jain</option>
              <option value="eggetarian">Eggetarian</option>
              <option value="nonveg">Non-Veg</option>
            </select>
          </div>

          <div>
            <label className="text-xs font-medium text-stone-500 mb-1 block">
              Max Budget (₹)
            </label>
            <input
              type="number"
              value={budget}
              onChange={(e) => setBudget(Number(e.target.value))}
              onBlur={() => initSession(city, diet, allergens, budget)}
              className="w-full rounded-lg border border-stone-200 px-3 py-2 bg-stone-50"
            />
          </div>
        </div>
      </aside>

      {/* Center Chat */}
      <main className="flex-1 flex flex-col h-[calc(100vh-2rem)] lg:h-screen">
        <div className="flex-1 overflow-y-auto p-4 lg:p-8 space-y-4">
          {messages.map((m, idx) => (
            <div key={idx} className={`flex flex-col ${m.role === "user" ? "items-end" : "items-start"}`}>
              <div
                className={`max-w-2xl rounded-2xl px-4 py-3 text-sm whitespace-pre-wrap ${
                  m.role === "user"
                    ? "bg-orange-500 text-white"
                    : "bg-white border border-orange-100 text-stone-800 shadow-sm"
                }`}
              >
                {m.content}
              </div>

              {m.tool_traces && m.tool_traces.length > 0 && (
                <div className="flex flex-wrap gap-1.5 mt-1.5">
                  {m.tool_traces.map((t, i) => (
                    <span
                      key={i}
                      className="text-[11px] px-2 py-0.5 rounded-full bg-orange-50 text-orange-700 border border-orange-200"
                    >
                      MCP: {t.tool}
                    </span>
                  ))}
                </div>
              )}

              {m.recommendations && m.recommendations.length > 0 && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-3 w-full max-w-2xl">
                  {m.recommendations.slice(0, 4).map((d) => (
                    <div
                      key={d.dish_id}
                      className="bg-white rounded-xl border border-stone-200 p-3.5 shadow-sm flex flex-col justify-between"
                    >
                      <div>
                        <div className="flex justify-between items-start gap-2">
                          <h3 className="font-semibold text-sm text-stone-900">{d.dish_name}</h3>
                          <span className="font-bold text-sm text-orange-600">₹{d.price_rupees}</span>
                        </div>
                        <p className="text-xs text-stone-500 mt-0.5">{d.restaurant_name}</p>
                        <div className="flex items-center gap-3 mt-2 text-xs text-stone-600">
                          <span className="flex items-center gap-1">
                            <Star className="w-3.5 h-3.5 text-amber-500 fill-amber-500" /> {d.rating}
                          </span>
                          <span className="flex items-center gap-1">
                            <Clock className="w-3.5 h-3.5 text-stone-400" /> {d.eta_minutes}m
                          </span>
                          <span className="uppercase text-[10px] px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 font-medium">
                            {d.jain_friendly ? "Jain" : d.veg_type}
                          </span>
                        </div>
                      </div>
                      <button
                        onClick={() => addToCart(d.dish_id)}
                        className="mt-3 w-full py-1.5 rounded-lg bg-orange-50 hover:bg-orange-100 text-orange-700 font-medium text-xs transition"
                      >
                        + Add to Cart
                      </button>
                    </div>
                  ))}
                </div>
              )}

              {m.order && (
                <div className="mt-3 bg-emerald-50 border border-emerald-200 rounded-xl p-3.5 text-xs text-emerald-900 flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                  <span>
                    Order <strong>{m.order.order_id.slice(0, 8)}</strong> — {m.order.status} (₹{m.order.total_rupees}, ETA {m.order.eta_minutes}m)
                  </span>
                </div>
              )}
            </div>
          ))}
          {loading && <div className="text-xs text-stone-400 animate-pulse">Genie is thinking...</div>}
        </div>

        {/* Suggestions & Input */}
        <div className="p-4 border-t border-orange-100 bg-white">
          {errorMsg && (
            <div className="mb-2 text-xs text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2 flex items-center gap-1.5">
              <AlertTriangle className="w-3.5 h-3.5" /> {errorMsg}
            </div>
          )}
          <div className="flex flex-wrap gap-2 mb-3">
            {SUGGESTIONS.map((s) => (
              <button
                key={s}
                onClick={() => sendMessage(s)}
                className="text-xs px-3 py-1.5 rounded-full bg-orange-50 hover:bg-orange-100 text-orange-800 border border-orange-200 flex items-center gap-1 transition"
              >
                <Sparkles className="w-3 h-3" /> {s}
              </button>
            ))}
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage(input);
            }}
            className="flex gap-2"
          >
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask Genie in English or Hinglish..."
              className="flex-1 rounded-xl border border-stone-200 px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-orange-400"
            />
            <button
              type="button"
              onClick={() => {
                const w = window as unknown as { SpeechRecognition?: new () => { lang: string; onresult: (e: { results: { [k: number]: { [k: number]: { transcript: string } } } }) => void; start: () => void }; webkitSpeechRecognition?: new () => { lang: string; onresult: (e: { results: { [k: number]: { [k: number]: { transcript: string } } } }) => void; start: () => void } };
                const SR = w.SpeechRecognition || w.webkitSpeechRecognition;
                if (!SR) {
                  setErrorMsg("Voice ordering is not supported in this browser.");
                  return;
                }
                const rec = new SR();
                rec.lang = "en-IN";
                rec.onresult = (ev) => {
                  const transcript = ev.results[0][0].transcript;
                  setInput(transcript);
                  sendMessage(transcript);
                };
                rec.start();
              }}
              title="Voice ordering"
              className="px-3 py-2.5 rounded-xl border border-stone-200 hover:bg-orange-50 text-stone-700 flex items-center"
            >
              <Mic className="w-4 h-4 text-orange-500" />
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-600 text-white flex items-center gap-1.5 text-sm font-medium transition"
            >
              <Send className="w-4 h-4" /> Send
            </button>
          </form>
        </div>
      </main>

      {/* Right Cart Panel */}
      <aside className="w-full lg:w-80 border-t lg:border-t-0 lg:border-l border-orange-100 bg-white p-5 flex flex-col justify-between">
        <div>
          <h2 className="font-bold text-base flex items-center gap-2 mb-4">
            <ShoppingBag className="w-4 h-4 text-orange-500" /> Live Cart
          </h2>
          {!cart || cart.items.length === 0 ? (
            <p className="text-xs text-stone-400">Your cart is empty. Ask Genie for recommendations!</p>
          ) : (
            <div className="space-y-3">
              {cart.restaurant && (
                <div className="text-xs font-medium text-stone-500 pb-2 border-b border-stone-100">
                  From {cart.restaurant.name} • ETA {cart.eta_minutes}m
                </div>
              )}
              {cart.items.map((item) => (
                <div key={item.dish_id} className="flex items-center justify-between text-sm">
                  <div className="flex-1 pr-2">
                    <p className="font-medium text-stone-800 text-xs">{item.dish_name}</p>
                    <p className="text-xs text-stone-500">₹{item.line_total_rupees}</p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={() => updateQty(item.dish_id, item.quantity - 1)}
                      className="p-1 rounded bg-stone-100 hover:bg-stone-200"
                    >
                      {item.quantity === 1 ? <Trash2 className="w-3 h-3" /> : <Minus className="w-3 h-3" />}
                    </button>
                    <span className="text-xs font-semibold w-4 text-center">{item.quantity}</span>
                    <button
                      onClick={() => updateQty(item.dish_id, item.quantity + 1)}
                      className="p-1 rounded bg-stone-100 hover:bg-stone-200"
                    >
                      <Plus className="w-3 h-3" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {cart && cart.items.length > 0 && (
          <div className="pt-4 border-t border-stone-100 space-y-2 text-xs">
            <div className="flex justify-between text-stone-600">
              <span>Subtotal</span>
              <span>₹{cart.subtotal_paise / 100}</span>
            </div>
            <div className="flex justify-between text-stone-600">
              <span>Delivery + GST</span>
              <span>₹{(cart.delivery_fee_paise + cart.taxes_paise) / 100}</span>
            </div>
            <div className="flex justify-between font-bold text-sm text-stone-900 pt-1">
              <span>Total Payable</span>
              <span>₹{cart.total_rupees}</span>
            </div>
            <button
              onClick={() => sendMessage("Order it")}
              className="w-full mt-2 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-600 text-white font-semibold text-sm transition"
            >
              Preview & Checkout
            </button>
          </div>
        )}
      </aside>

      {authModal && (
        <div className="fixed inset-0 bg-black/40 flex items-center justify-center p-4 z-50">
          <div className="bg-white rounded-2xl p-6 w-full max-w-sm space-y-4 shadow-xl">
            <h3 className="font-bold text-lg">
              {authModal === "login" ? "Log in to Twiggy" : "Create Twiggy Account"}
            </h3>
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                setErrorMsg(null);
                const endpoint = authModal === "login" ? "/api/auth/login" : "/api/auth/signup";
                const payload =
                  authModal === "login"
                    ? { email: authEmail, password: authPassword }
                    : {
                        name: authName,
                        email: authEmail,
                        password: authPassword,
                        city,
                        diet,
                        allergens,
                        default_budget: budget,
                      };
                const res = await fetch(`${API_URL}${endpoint}`, {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify(payload),
                });
                const data = await res.json();
                if (!res.ok) {
                  setErrorMsg(data.detail || "Authentication failed");
                  return;
                }
                setToken(data.access_token);
                setLoggedInUser(authEmail);
                setAuthModal(null);
                setConversationId(null);
                await refreshCart(data.access_token);
              }}
              className="space-y-3 text-sm"
            >
              {authModal === "signup" && (
                <input
                  required
                  value={authName}
                  onChange={(e) => setAuthName(e.target.value)}
                  placeholder="Full Name"
                  className="w-full rounded-lg border border-stone-200 px-3 py-2"
                />
              )}
              <input
                required
                type="email"
                value={authEmail}
                onChange={(e) => setAuthEmail(e.target.value)}
                placeholder="Email"
                className="w-full rounded-lg border border-stone-200 px-3 py-2"
              />
              <input
                required
                type="password"
                minLength={6}
                value={authPassword}
                onChange={(e) => setAuthPassword(e.target.value)}
                placeholder="Password (min 6 chars)"
                className="w-full rounded-lg border border-stone-200 px-3 py-2"
              />
              <div className="flex gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setAuthModal(null)}
                  className="flex-1 py-2 rounded-lg border border-stone-200"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="flex-1 py-2 rounded-lg bg-orange-500 text-white font-medium"
                >
                  {authModal === "login" ? "Log In" : "Sign Up"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
