------------------------------ MODULE ZipCache ------------------------------
(***************************************************************************)
(* The zip cache of stacfs: extraction workers, waiting reads, handles,    *)
(* zip drops, and the byte budget (DESIGN.md section 8.7, D34).            *)
(* docs/tla/README.md maps each action to the code.                        *)
(***************************************************************************)
EXTENDS Integers, Sequences, FiniteSets, TLC

CONSTANTS Readers, Urls, M, Count, Cache, Jump, Retries, Idle

None == 0
Members == 1..M
End == M + 1
Inst == 1..Cardinality(Readers)
Min(S) == CHOOSE x \in S : \A y \in S : x <= y
Elems(s) == {s[k] : k \in DOMAIN s}
Without(s, m) == SelectSeq(s, LAMBDA x : x /= m)
Latest(w) == IF w = <<>> THEN None ELSE w[Len(w)]
Perms == Permutations(Readers)

VARIABLES
    live, made, url, stale,
    done, failed, wanted, pins, cursor, gen, running, dropped,
    used, part,
    wpc, pos, cur, fin, ended, misses, tr,
    rpc, rmem, rarch, rgen

zips == <<live, made, url, stale>>
state == <<done, failed, wanted, pins, cursor, gen, running, dropped>>
worker == <<wpc, pos, cur, fin, ended, misses, tr>>
reader == <<rpc, rmem, rarch, rgen>>
vars == <<zips, state, used, part, worker, reader>>

Init ==
    /\ live = <<>>
    /\ made = 0
    /\ url = [i \in Inst |-> CHOOSE u \in Urls : TRUE]
    /\ stale = [i \in Inst |-> FALSE]
    /\ done = [i \in Inst |-> {}]
    /\ failed = [i \in Inst |-> {}]
    /\ wanted = [i \in Inst |-> <<>>]
    /\ pins = [i \in Inst |-> [m \in Members |-> 0]]
    /\ cursor = [i \in Inst |-> 0]
    /\ gen = [i \in Inst |-> 0]
    /\ running = [i \in Inst |-> FALSE]
    /\ dropped = [i \in Inst |-> FALSE]
    /\ used = 0
    /\ part = [i \in Inst |-> None]
    /\ wpc = [i \in Inst |-> "idle"]
    /\ pos = [i \in Inst |-> 0]
    /\ cur = [i \in Inst |-> None]
    /\ fin = [i \in Inst |-> 0]
    /\ ended = [i \in Inst |-> FALSE]
    /\ misses = [i \in Inst |-> 0]
    /\ tr = [i \in Inst |-> FALSE]
    /\ rpc = [r \in Readers |-> "start"]
    /\ rmem = [r \in Readers |-> None]
    /\ rarch = [r \in Readers |-> None]
    /\ rgen = [r \in Readers |-> 0]

Open(i) == Members \ (done[i] \cup failed[i])

Start(i, w) ==
    IF w /= <<>> THEN Latest(w)
    ELSE LET o == Open(i)
             later == {m \in o : m >= cursor[i]}
         IN IF later /= {} THEN Min(later)
            ELSE IF o /= {} THEN Min(o) ELSE None

Kickable(i, w, u) ==
    /\ ~running[i]
    /\ ~dropped[i]
    /\ LET s == Start(i, w) IN s /= None /\ (s \in Elems(w) \/ u + 1 <= Cache)

Spawn(K) ==
    /\ running' = [i \in Inst |-> running[i] \/ i \in K]
    /\ wpc' = [i \in Inst |-> IF i \in K THEN "first" ELSE wpc[i]]
    /\ misses' = [i \in Inst |-> IF i \in K THEN 0 ELSE misses[i]]

Want(w, i, m) ==
    IF m \in done[i] \cup failed[i] THEN w
    ELSE [w EXCEPT ![i] = Append(Without(@, m), m)]

Wake == [r \in Readers |-> IF rpc[r] = "wait" THEN "woken" ELSE rpc[r]]

Ready(i, m, g) ==
    m \in done[i] \/ m \in failed[i] \/ dropped[i] \/ gen[i] /= g

Outcome(i, m) == IF m \in done[i] THEN "serve" ELSE "release"

Freed(D) ==
    Cardinality({p \in D \X Members : p[2] \in done[p[1]] /\ pins[p[1]][p[2]] = 0})

Hold(r) ==
    /\ rpc[r] = "start"
    /\ \E u \in Urls, m \in Members :
        LET idle == {i \in Elems(live) : stale[i]}
            rest == SelectSeq(live, LAMBDA i : i \notin idle)
            hit == {i \in Elems(rest) : url[i] = u}
            new == hit = {}
            n == IF new THEN made + 1 ELSE CHOOSE i \in hit : TRUE
            over == IF new THEN Len(rest) - Count + 1 ELSE 0
            lru == {rest[k] : k \in 1..over}
            D == idle \cup lru
            later == Append(SelectSeq(rest, LAMBDA i : i \notin lru /\ i /= n), n)
            u2 == used - Freed(D)
            w2 == Want(wanted, n, m)
            K == {i \in Elems(later) : Kickable(i, w2[i], u2)}
        IN /\ live' = later
           /\ made' = IF new THEN made + 1 ELSE made
           /\ url' = IF new THEN [url EXCEPT ![n] = u] ELSE url
           /\ stale' = [stale EXCEPT ![n] = FALSE]
           /\ dropped' = [i \in Inst |-> dropped[i] \/ i \in D]
           /\ done' = [i \in Inst |->
                         IF i \in D THEN {x \in done[i] : pins[i][x] > 0} ELSE done[i]]
           /\ used' = u2
           /\ pins' = [pins EXCEPT ![n][m] = @ + 1]
           /\ wanted' = w2
           /\ Spawn(K)
           /\ rpc' = [(IF D = {} THEN rpc ELSE Wake) EXCEPT ![r] = "read"]
           /\ rmem' = [rmem EXCEPT ![r] = m]
           /\ rarch' = [rarch EXCEPT ![r] = n]
           /\ UNCHANGED <<failed, cursor, gen, part, pos, cur, fin, ended, tr, rgen>>

ReadStart(r) ==
    /\ rpc[r] = "read"
    /\ LET i == rarch[r]
           m == rmem[r]
           w2 == Want(wanted, i, m)
           K == IF w2 /= wanted /\ Kickable(i, w2[i], used) THEN {i} ELSE {}
       IN /\ live' = IF dropped[i] THEN live ELSE Append(Without(live, i), i)
          /\ stale' = [stale EXCEPT ![i] = FALSE]
          /\ wanted' = w2
          /\ Spawn(K)
          /\ rgen' = [rgen EXCEPT ![r] = gen[i]]
          /\ rpc' = [rpc EXCEPT ![r] =
                       IF Ready(i, m, gen[i]) THEN Outcome(i, m) ELSE "wait"]
          /\ UNCHANGED <<made, url, done, failed, pins, cursor, gen, dropped,
                         used, part, pos, cur, fin, ended, tr, rmem, rarch>>

ReadWake(r) ==
    /\ rpc[r] = "woken"
    /\ LET i == rarch[r]
           m == rmem[r]
       IN rpc' = [rpc EXCEPT ![r] =
                    IF Ready(i, m, rgen[r]) THEN Outcome(i, m) ELSE "wait"]
    /\ UNCHANGED <<zips, state, used, part, worker, rmem, rarch, rgen>>

Serve(r) ==
    /\ rpc[r] = "serve"
    /\ rpc' = [rpc EXCEPT ![r] = "release"]
    /\ UNCHANGED <<zips, state, used, part, worker, rmem, rarch, rgen>>

Release(r) ==
    /\ rpc[r] = "release"
    /\ LET i == rarch[r]
           m == rmem[r]
           left == pins[i][m] - 1
           gone == dropped[i] /\ left = 0 /\ m \in done[i]
           u2 == IF gone THEN used - 1 ELSE used
           K == IF dropped[i]
                THEN {j \in Elems(live) : Kickable(j, wanted[j], u2)} ELSE {}
       IN /\ pins' = [pins EXCEPT ![i][m] = left]
          /\ done' = IF gone THEN [done EXCEPT ![i] = @ \ {m}] ELSE done
          /\ used' = u2
          /\ Spawn(K)
          /\ rpc' = [rpc EXCEPT ![r] = "end"]
          /\ UNCHANGED <<zips, failed, wanted, cursor, gen, dropped, part,
                         pos, cur, fin, ended, tr, rmem, rarch, rgen>>

Fail(i) ==
    /\ gen' = [gen EXCEPT ![i] = @ + 1]
    /\ rpc' = Wake

Stop(i) ==
    /\ running' = [running EXCEPT ![i] = FALSE]
    /\ wpc' = [wpc EXCEPT ![i] = "idle"]

First(i) ==
    /\ wpc[i] = "first"
    /\ LET s0 == IF dropped[i] THEN None ELSE Start(i, wanted[i])
           s == IF s0 /= None /\ s0 \notin Elems(wanted[i]) /\ used + 1 > Cache
                THEN None ELSE s0
       IN IF s = None
          THEN /\ Stop(i)
               /\ UNCHANGED <<pos, fin, ended, tr>>
          ELSE /\ wpc' = [wpc EXCEPT ![i] = "next"]
               /\ pos' = [pos EXCEPT ![i] = s]
               /\ fin' = [fin EXCEPT ![i] = 0]
               /\ ended' = [ended EXCEPT ![i] = FALSE]
               /\ tr' = [tr EXCEPT ![i] = FALSE]
               /\ UNCHANGED running
    /\ UNCHANGED <<zips, done, failed, wanted, pins, cursor, gen, dropped,
                   used, part, cur, misses, reader>>

Ahead(i, p) ==
    LET t == Latest(wanted[i])
        f == {m \in Open(i) : m >= p}
    IN IF dropped[i] \/ (t /= None /\ ~(p <= t /\ t <= p + Jump)) THEN None
       ELSE IF f = {} THEN None
       ELSE IF Min(f) - p <= Jump THEN Min(f) ELSE None

Next(i) ==
    /\ wpc[i] = "next"
    /\ IF pos[i] = End
       THEN /\ wpc' = [wpc EXCEPT ![i] = "after"]
            /\ UNCHANGED <<cursor, pos, cur, ended>>
       ELSE LET f == Ahead(i, pos[i])
            IN /\ cursor' = [cursor EXCEPT ![i] = pos[i]]
               /\ CASE f = None ->
                         /\ ended' = [ended EXCEPT ![i] = TRUE]
                         /\ wpc' = [wpc EXCEPT ![i] = "after"]
                         /\ UNCHANGED <<pos, cur>>
                    [] f > pos[i] ->
                         /\ pos' = [pos EXCEPT ![i] = f]
                         /\ UNCHANGED <<wpc, cur, ended>>
                    [] OTHER ->
                         /\ cur' = [cur EXCEPT ![i] = f]
                         /\ wpc' = [wpc EXCEPT ![i] = "begin"]
                         /\ UNCHANGED <<pos, ended>>
    /\ UNCHANGED <<zips, done, failed, wanted, pins, gen, running, dropped,
                   used, part, fin, misses, tr, reader>>

Evictable(i) ==
    {p \in Elems(live) \X Members : p[2] \in done[p[1]] /\ pins[p[1]][p[2]] = 0}

Reserve(i, m, E) ==
    LET w == m \in Elems(wanted[i])
        C == Evictable(i)
        need == used + 1 - Cache
    IN IF ~w \/ dropped[i] \/ used + 1 <= Cache THEN E = {}
       ELSE IF Cardinality(C) >= need THEN E \subseteq C /\ Cardinality(E) = need
       ELSE E = C

Begin(i) ==
    /\ wpc[i] = "begin"
    /\ LET m == cur[i]
           w == m \in Elems(wanted[i])
       IN \E E \in SUBSET Evictable(i) :
            /\ Reserve(i, m, E)
            /\ LET u1 == used - Cardinality(E)
                   fits == ~dropped[i] /\ u1 + 1 <= Cache
               IN /\ done' = [j \in Inst |-> done[j] \ {x \in Members : <<j, x>> \in E}]
                  /\ used' = IF fits THEN u1 + 1 ELSE u1
                  /\ part' = IF fits THEN [part EXCEPT ![i] = m] ELSE part
                  /\ wpc' = [wpc EXCEPT ![i] = IF fits THEN "data" ELSE "after"]
                  /\ ended' = [ended EXCEPT ![i] = ~fits]
                  /\ IF w /\ ~fits
                     THEN /\ Fail(i)
                          /\ wanted' = [wanted EXCEPT ![i] = <<>>]
                     ELSE UNCHANGED <<gen, rpc, wanted>>
    /\ UNCHANGED <<zips, failed, pins, cursor, running, dropped,
                   pos, cur, fin, misses, tr, rmem, rarch, rgen>>

BeginFails(i) ==
    /\ wpc[i] = "begin"
    /\ ~dropped[i]
    /\ Fail(i)
    /\ wanted' = [wanted EXCEPT ![i] = <<>>]
    /\ Stop(i)
    /\ cur' = [cur EXCEPT ![i] = None]
    /\ UNCHANGED <<zips, done, failed, pins, cursor, dropped, used, part,
                   pos, fin, ended, misses, tr, rmem, rarch, rgen>>

Keeps(i) ==
    LET m == cur[i]
        t == Latest(wanted[i])
    IN /\ ~dropped[i]
       /\ m \in Elems(wanted[i]) \/ t = None \/ (pos[i] <= t /\ t <= pos[i] + Jump)

Data(i) ==
    /\ wpc[i] = "data"
    /\ IF Keeps(i)
       THEN /\ wpc' = [wpc EXCEPT ![i] = "finish"]
            /\ UNCHANGED <<used, part, cur, ended>>
       ELSE /\ used' = used - 1
            /\ part' = [part EXCEPT ![i] = None]
            /\ cur' = [cur EXCEPT ![i] = None]
            /\ ended' = [ended EXCEPT ![i] = TRUE]
            /\ wpc' = [wpc EXCEPT ![i] = "after"]
    /\ UNCHANGED <<zips, state, pos, fin, misses, tr, reader>>

Finish(i) ==
    /\ wpc[i] = "finish"
    /\ \E ok \in BOOLEAN :
        LET m == cur[i]
            keep == ok /\ ~dropped[i]
        IN /\ wanted' = [wanted EXCEPT ![i] = Without(@, m)]
           /\ done' = IF keep THEN [done EXCEPT ![i] = @ \cup {m}] ELSE done
           /\ used' = IF keep THEN used ELSE used - 1
           /\ failed' = IF ok THEN failed ELSE [failed EXCEPT ![i] = @ \cup {m}]
           /\ fin' = [fin EXCEPT ![i] = @ + 1]
           /\ part' = [part EXCEPT ![i] = None]
           /\ cur' = [cur EXCEPT ![i] = None]
           /\ pos' = [pos EXCEPT ![i] = m + 1]
           /\ wpc' = [wpc EXCEPT ![i] = "next"]
           /\ rpc' = Wake
    /\ UNCHANGED <<zips, pins, cursor, gen, running, dropped,
                   ended, misses, tr, rmem, rarch, rgen>>

Broken(i) ==
    /\ wpc[i] \in {"next", "data"}
    /\ wpc' = [wpc EXCEPT ![i] = "after"]
    /\ tr' = [tr EXCEPT ![i] = TRUE]
    /\ UNCHANGED <<zips, state, used, part, pos, cur, fin, ended, misses, reader>>

WriteFails(i) ==
    /\ wpc[i] = "data"
    /\ used' = used - 1
    /\ part' = [part EXCEPT ![i] = None]
    /\ cur' = [cur EXCEPT ![i] = None]
    /\ Fail(i)
    /\ wanted' = [wanted EXCEPT ![i] = <<>>]
    /\ Stop(i)
    /\ UNCHANGED <<zips, done, failed, pins, cursor, dropped,
                   pos, fin, ended, misses, tr, rmem, rarch, rgen>>

After(i) ==
    /\ wpc[i] = "after"
    /\ LET held == part[i] /= None
           ms == IF fin[i] > 0 THEN 0
                 ELSE IF tr[i] \/ ~ended[i] THEN misses[i] + 1 ELSE misses[i]
       IN /\ used' = IF held THEN used - 1 ELSE used
          /\ part' = [part EXCEPT ![i] = None]
          /\ cur' = [cur EXCEPT ![i] = None]
          /\ misses' = [misses EXCEPT ![i] = ms]
          /\ IF ms > Retries
             THEN /\ Fail(i)
                  /\ wanted' = [wanted EXCEPT ![i] = <<>>]
                  /\ Stop(i)
             ELSE /\ wpc' = [wpc EXCEPT ![i] = "first"]
                  /\ UNCHANGED <<gen, rpc, wanted, running>>
    /\ UNCHANGED <<zips, done, failed, pins, cursor, dropped,
                   pos, fin, ended, tr, rmem, rarch, rgen>>

Tick(i) ==
    /\ Idle
    /\ i \in Elems(live)
    /\ ~stale[i]
    /\ stale' = [stale EXCEPT ![i] = TRUE]
    /\ UNCHANGED <<live, made, url, state, used, part, worker, reader>>

Done ==
    /\ \A r \in Readers : rpc[r] = "end"
    /\ \A i \in Inst : wpc[i] = "idle"
    /\ UNCHANGED vars

Reader(r) == Hold(r) \/ ReadStart(r) \/ ReadWake(r) \/ Serve(r) \/ Release(r)

Work(i) == First(i) \/ Next(i) \/ Begin(i) \/ Data(i) \/ Finish(i) \/ After(i)

Faults(i) == Broken(i) \/ WriteFails(i) \/ BeginFails(i) \/ Tick(i)

Step ==
    \/ \E r \in Readers : Reader(r)
    \/ \E i \in Inst : Work(i) \/ Faults(i)
    \/ Done

Fairness ==
    /\ \A r \in Readers : WF_vars(Reader(r))
    /\ \A i \in Inst : WF_vars(Work(i))

Spec == Init /\ [][Step]_vars /\ Fairness

UsedExact ==
    used = Cardinality({p \in Inst \X Members : p[2] \in done[p[1]]})
           + Cardinality({i \in Inst : part[i] /= None})

UsedBounded == used <= Cache

ServeChecked == \A r \in Readers : rpc[r] = "serve" => rmem[r] \in done[rarch[r]]

OneWorker == \A i \in Inst : running[i] <=> wpc[i] /= "idle"

WantedOpen == \A i \in Inst : Elems(wanted[i]) \cap (done[i] \cup failed[i]) = {}

DroppedKeepsPinned ==
    \A i \in Inst : dropped[i] => \A m \in done[i] : pins[i][m] > 0

PartOwned ==
    \A i \in Inst : part[i] /= None =>
        part[i] = cur[i] /\ wpc[i] \in {"data", "finish", "after"}

LiveBound == Len(live) <= Count

ReadsEnd == \A r \in Readers : <>(rpc[r] = "end")

Quiet == <>[](\A i \in Inst : wpc[i] = "idle")
=============================================================================
