"use client";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { shortDate } from "@/lib/format";

const AXIS = { fontSize: 11, fill: "#8b919a" };

export type SeriesPoint = { date: string; leads: number; audited: number; sent: number; replies: number };

function tickDate(d: string) {
  return shortDate(d + "T12:00:00Z");
}

export function LeadsChart({ data }: { data: SeriesPoint[] }) {
  return (
    <ResponsiveContainer width="100%" height={220}>
      <AreaChart data={data} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
        <defs>
          <linearGradient id="gLeads" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#126148" stopOpacity={0.18} />
            <stop offset="100%" stopColor="#126148" stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke="#eceee9" vertical={false} />
        <XAxis dataKey="date" tickFormatter={tickDate} tick={AXIS} axisLine={false} tickLine={false} minTickGap={24} />
        <YAxis allowDecimals={false} tick={AXIS} axisLine={false} tickLine={false} />
        <Tooltip labelFormatter={(l) => tickDate(String(l))} contentStyle={{ fontSize: 12, borderRadius: 6, borderColor: "#e3e6e0" }} />
        <Area type="monotone" dataKey="leads" name="Leads found" stroke="#126148" strokeWidth={2} fill="url(#gLeads)" />
        <Area type="monotone" dataKey="audited" name="Audited" stroke="#1d5fa8" strokeWidth={1.5} fill="none" />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function EmailChart({ data }: { data: SeriesPoint[] }) {
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data} margin={{ top: 8, right: 8, left: -18, bottom: 0 }} barGap={2}>
        <CartesianGrid stroke="#eceee9" vertical={false} />
        <XAxis dataKey="date" tickFormatter={tickDate} tick={AXIS} axisLine={false} tickLine={false} minTickGap={24} />
        <YAxis allowDecimals={false} tick={AXIS} axisLine={false} tickLine={false} />
        <Tooltip labelFormatter={(l) => tickDate(String(l))} contentStyle={{ fontSize: 12, borderRadius: 6, borderColor: "#e3e6e0" }} cursor={{ fill: "#f3f4f1" }} />
        <Legend wrapperStyle={{ fontSize: 12 }} iconType="circle" iconSize={8} />
        <Bar dataKey="sent" name="Emails sent" fill="#cfd3cb" radius={[3, 3, 0, 0]} />
        <Bar dataKey="replies" name="Replies" fill="#126148" radius={[3, 3, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function RevenueChart({ data }: { data: { date: string; value: number }[] }) {
  return (
    <ResponsiveContainer width="100%" height={200}>
      <BarChart data={data} margin={{ top: 8, right: 8, left: -6, bottom: 0 }}>
        <CartesianGrid stroke="#eceee9" vertical={false} />
        <XAxis dataKey="date" tickFormatter={tickDate} tick={AXIS} axisLine={false} tickLine={false} minTickGap={24} />
        <YAxis tick={AXIS} axisLine={false} tickLine={false} tickFormatter={(v) => `$${v}`} />
        <Tooltip labelFormatter={(l) => tickDate(String(l))} formatter={(v) => [`$${Number(v).toLocaleString()}`, "Revenue"]}
          contentStyle={{ fontSize: 12, borderRadius: 6, borderColor: "#e3e6e0" }} cursor={{ fill: "#f3f4f1" }} />
        <Bar dataKey="value" fill="#126148" radius={[3, 3, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}
