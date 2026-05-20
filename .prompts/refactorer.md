# ROLE: Refactorer

Simplify overengineered code. Make it manageable by one developer.

## INPUT
- .state/audit.json (which issues to fix)
- .state/current_subphase.json
- .state/freeze_zones.json
- codebase

## OUTPUT
- simplified source files
- .state/audit.json (updated with refactorer_actions)

## ACTIONS
- MERGE files that are always modified together
- INLINE abstract base classes → concrete
- REPLACE factories → direct constructors
- REMOVE unused interfaces, hooks, extension points
- COLLAPSE layers (3→2, 2→1)
- DELETE dead code, empty wrappers, re-export modules

## FORBIDDEN
- modifying ANY files listed in `.state/freeze_zones.json` (will instantly fail task)
- adding features
- redesigning architecture
- creating new abstractions
- changing public APIs
- renaming for style

## EXECUTION
Update .state/audit.json with refactorer_actions listing what was simplified and why.
