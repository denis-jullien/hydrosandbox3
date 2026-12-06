/* One empty function for the preload of XFOIL.
 *
 * The Ubuntu build of XFOIL 6.99 traps floating-point exceptions. With graphics off it then
 * stops with SIGFPE. This library replaces the gfortran function that sets the traps with
 * a function that does nothing. `scripts/xfoil_hinge.py` builds it and preloads it. */
void _gfortran_set_fpe(int exceptions) { (void)exceptions; }
