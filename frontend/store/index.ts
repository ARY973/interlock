import { configureStore } from '@reduxjs/toolkit';
import { useDispatch, useSelector } from 'react-redux';

import { createResourceSlice } from './createResourceSlice';
import { createAsyncThunk, createSlice } from '@reduxjs/toolkit';
import { apiGet, apiSend } from './api-config';
import type {
  Action, Agent, AgentMessage, AgentStatus, Incident, Policy, Run, Stats,
} from './types';

/* ------------------------------------------------------------------ reads */

const agents = createResourceSlice<Agent>('agents', 'agents/');
const actions = createResourceSlice<Action>('actions', 'actions/');
const policies = createResourceSlice<Policy>('policies', 'policies/');
const runs = createResourceSlice<Run>('runs', 'runs/');
const incidents = createResourceSlice<Incident>('incidents', 'incidents/');
/**
 * Actions waiting on a person.
 *
 * The same endpoint as `actions`, asked a different question: the server's
 * `pending_holds=true` means held, undecided and not past its deadline. It is
 * its own slice rather than a selector over `actions` because the Live screen
 * caps that stream at 60 rows, and a hold must never fall off the end of it.
 */
const holds = createResourceSlice<Action>('holds', 'actions/');
const messages = createResourceSlice<AgentMessage>('messages', 'messages/');

export const fetchAgents = agents.fetchAll;
export const fetchActions = actions.fetchAll;
export const fetchPolicies = policies.fetchAll;
export const fetchRuns = runs.fetchAll;
export const fetchIncidents = incidents.fetchAll;
export const fetchHolds = holds.fetchAll;
export const fetchMessages = messages.fetchAll;

/* Stats is a single object rather than a list, so it gets its own small slice. */
const emptyStats: Stats = {
  agents_working: 0, actions_today: 0, flagged: 0, blocked: 0, open_incidents: 0,
};

export const fetchStats = createAsyncThunk('stats/fetch', async () =>
  apiGet<Stats>('stats/')
);

const statsSlice = createSlice({
  name: 'stats',
  initialState: { data: emptyStats, error: null as string | null },
  reducers: {},
  extraReducers: (builder) => {
    builder
      .addCase(fetchStats.fulfilled, (state, action) => {
        state.data = action.payload;
        state.error = null;
      })
      .addCase(fetchStats.rejected, (state, action) => {
        state.error = action.error.message ?? 'Could not reach the API';
      });
  },
});

/** One run with its full action chain. Fetched on demand, not polled in bulk. */
export const fetchRunDetail = createAsyncThunk('runDetail/fetch', async (id: number) =>
  apiGet<Run>(`runs/${id}/`)
);

const runDetailSlice = createSlice({
  name: 'runDetail',
  initialState: { data: null as Run | null, loading: false, error: null as string | null },
  reducers: {},
  extraReducers: (builder) => {
    builder
      .addCase(fetchRunDetail.pending, (state) => { state.loading = true; })
      .addCase(fetchRunDetail.fulfilled, (state, action) => {
        state.loading = false;
        state.data = action.payload;
        state.error = null;
      })
      .addCase(fetchRunDetail.rejected, (state, action) => {
        state.loading = false;
        state.error = action.error.message ?? 'Could not load that run';
      });
  },
});

/* ----------------------------------------------------------------- writes */

export const createPolicy = createAsyncThunk(
  'policies/create',
  async (body: Partial<Policy>) => apiSend<Policy>('POST', 'policies/', body)
);

export const updatePolicy = createAsyncThunk(
  'policies/update',
  async ({ id, ...body }: Partial<Policy> & { id: number }) =>
    apiSend<Policy>('PATCH', `policies/${id}/`, body)
);

export const deletePolicy = createAsyncThunk('policies/delete', async (id: number) => {
  await apiSend<void>('DELETE', `policies/${id}/`);
  return id;
});

export const setAgentStatus = createAsyncThunk(
  'agents/setStatus',
  async ({ id, status }: { id: number; status: AgentStatus }) =>
    apiSend<Agent>('PATCH', `agents/${id}/`, { status })
);

export const decideHold = createAsyncThunk(
  'holds/decide',
  async ({
    id,
    decision,
    note,
  }: {
    id: number;
    decision: 'approve' | 'deny';
    note?: string;
  }) => apiSend<Action>('POST', `actions/${id}/decide/`, { decision, note: note ?? '' })
);

export const resolveIncident = createAsyncThunk(
  'incidents/resolve',
  async ({ id, status, note }: { id: number; status: string; note?: string }) =>
    apiSend<Incident>('PATCH', `incidents/${id}/`, { status, note: note ?? '' })
);

/* ------------------------------------------------------------------ store */

export const store = configureStore({
  reducer: {
    agents: agents.reducer,
    actions: actions.reducer,
    policies: policies.reducer,
    runs: runs.reducer,
    incidents: incidents.reducer,
    holds: holds.reducer,
    messages: messages.reducer,
    stats: statsSlice.reducer,
    runDetail: runDetailSlice.reducer,
  },
});

export type RootState = ReturnType<typeof store.getState>;

/**
 * The holds the console should act on.
 *
 * The server already means exactly this by `pending_holds=true`, so this is
 * belt and braces — but an API that predates that parameter ignores it and
 * returns every action, which would render the whole feed as holds. That is a
 * real window during a deploy, and a wrong console is worse than a late one.
 */
export const selectPendingHolds = (state: RootState): Action[] =>
  state.holds.data.filter(
    (a) => a.verdict === 'held' && a.effective_hold_state === 'pending'
  );
export type AppDispatch = typeof store.dispatch;

export const useAppDispatch = () => useDispatch<AppDispatch>();
export const useAppSelector = <T,>(selector: (state: RootState) => T) =>
  useSelector(selector);
