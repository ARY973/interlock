/**
 * One slice shape, six resources.
 *
 * Every list endpoint needs the same three states and the same three reducers,
 * so writing them out per resource would be six copies of one idea and six
 * places for them to drift. This factory is the DRY answer: each resource
 * declares its name and path and gets a typed thunk plus a reducer.
 */

import { createAsyncThunk, createSlice } from '@reduxjs/toolkit';

import { apiGet } from './api-config';

export type ResourceState<T> = {
  data: T[];
  loading: boolean;
  /** Null until something fails. Kept so a screen can say what went wrong. */
  error: string | null;
  /** False until the first response lands, so screens can tell empty from unloaded. */
  loaded: boolean;
};

export function createResourceSlice<T>(name: string, path: string) {
  const initialState: ResourceState<T> = {
    data: [],
    loading: false,
    error: null,
    loaded: false,
  };

  const fetchAll = createAsyncThunk<T[], string | undefined>(
    `${name}/fetchAll`,
    async (query) => apiGet<T[]>(query ? `${path}?${query}` : path)
  );

  const slice = createSlice({
    name,
    initialState,
    reducers: {},
    extraReducers: (builder) => {
      builder
        .addCase(fetchAll.pending, (state) => {
          state.loading = true;
          // Deliberately keep the previous data visible while refetching: at a
          // 1.5s poll, blanking the stream on every tick would strobe.
        })
        .addCase(fetchAll.fulfilled, (state, action) => {
          state.loading = false;
          state.loaded = true;
          state.error = null;
          state.data = action.payload as never;
        })
        .addCase(fetchAll.rejected, (state, action) => {
          state.loading = false;
          state.error = action.error.message ?? 'Could not reach the API';
        });
    },
  });

  return { fetchAll, reducer: slice.reducer, actions: slice.actions };
}
