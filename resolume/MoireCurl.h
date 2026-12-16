// The spirals' curl, as the app draws it (blend.py: CURLS, curl_target, bend_at, curl_at):
// a bend from -1 to 1 that the spiral patterns multiply their radius term by. +1 bends the
// arms clockwise going out (trailing a counterclockwise turn), 0 straightens them.
#pragma once
#include <FFGLSDK.h>
#include <algorithm>
#include <cmath>

// Same order as blend.CURLS, so OSC sends the same index to the app and the plugins.
static const std::vector< ffglqs::ParamOption::Option > kCurls = {
	{ "Follow spin", 0 }, { "Clockwise", 1 }, { "Counterclockwise", 2 },
};

// Following the spin, the arms trail behind the turn as LiquidTurntable's spiral's do: the
// frame's edge lags kTrailTurns behind the centre (Reach). When the spin reverses they ease
// through straight to the other side over kCurlSeconds on an S-curve, and a stopped spiral
// keeps the last way. The spin eases with them (Speed): the spiral slows, stops as the arms
// straighten and comes back the other way (blend.spin_lag).
struct Curl
{
	static constexpr double kCurlSeconds = 5.0;   // a whole reversal, -1 to 1 (blend.CURL_SECONDS)
	static constexpr double kTrailTurns = 0.5;    // blend.TRAIL_TURNS
	double bend = 1.0, from = 1.0, to = 1.0, elapsed = 0.0;
	bool started = false;

	// How far round the arms are, -1..1 (blend.bend_at), dt seconds on.
	double Step( float curl, double spin, double dt )
	{
		int c = (int)( curl + 0.5f );
		double target = to;
		if( c == 1 || ( c == 0 && spin > 0.0 ) )
			target = -1.0;
		else if( c == 2 || ( c == 0 && spin < 0.0 ) )
			target = 1.0;
		if( !started )
			bend = from = to = target;     // opens trailing the spin, not winding round
		started = true;
		if( target != to )
		{
			from = bend;
			to = target;
			elapsed = 0.0;
		}
		elapsed += dt;
		double end = std::abs( to - from ) * kCurlSeconds / 2.0;
		double x = end > 0.0 ? std::min( 1.0, elapsed / end ) : 1.0;
		bend = from + ( to - from ) * x * x * ( 3.0 - 2.0 * x );
		return bend;
	}

	// What Step's +-1 is as the pattern's radius term (blend.curl_reach): 1, the pattern's own
	// winding, unless the arms follow the spin; then kTrailTurns as a share of the winding the
	// pattern has out to the frame's edge. spacing: px; ref: the frame's long side, px.
	static double Reach( float curl, float pattern, double spacing, double count, double ref )
	{
		int p = (int)( pattern + 0.5f );
		if( (int)( curl + 0.5f ) != 0 || ( p != 5 && p != 6 ) )
			return 1.0;
		double n = std::max( 1.0, std::floor( count + 0.5 ) ), edge = ref / 2.0;
		double winding = ( p == 5 ? edge / spacing : std::log( edge + 1.0 ) * ref / ( 8.0 * spacing ) ) / n;
		return winding > 0.0 ? std::min( 1.0, kTrailTurns / winding ) : 1.0;
	}

	// The spin to turn at now: eased while a following spiral winds round, else spin itself.
	double Speed( float curl, float pattern, double spin ) const
	{
		int p = (int)( pattern + 0.5f );
		bool spiral = p == 5 || p == 6;   // blend.CURLED: Spiral, Log spiral
		if( (int)( curl + 0.5f ) != 0 || !spiral )
			return spin;
		return spin - std::abs( spin ) * ( bend - to );
	}
};
