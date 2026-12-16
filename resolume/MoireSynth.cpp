// "Moire Synth": two Magic Moire Studio patterns (carriers A and B) interfering in one
// Resolume (FFGL 2) source. The drawing is in shaders/MoireField.glsl + MoireSynth.frag (embedded
// at build time as kMoireSynthFrag); this file declares the parameters and decides what
// is on screen each frame, so that no live change ever makes the picture jump:
//  * rates (Spin, Drift, Colour drift) glide to a new speed and are added up into positions;
//  * choices (pattern + count, mix mode, style, palette + colour cycles, background) morph
//    from the old to the new over Morph time; a change during a morph waits, then the
//    next morph goes straight to the newest value;
//  * everything else (offsets, angle, spacing, weight, depth, softness, colour) is smoothed.
//
// Parameter names are the plugin's public contract: what Resolume saves in compositions
// and builds OSC addresses from. They read as paths, group_name (a_spin, mix_mode,
// look_palette), and match the collapsible groups Resolume shows. Rename one and saved
// decks and OSC layouts stop reaching it.
#include <FFGLSDK.h>
#include <algorithm>
#include <array>
#include <cmath>
#include "MoireCurl.h"
#include "MoireSynthFrag.h"

using namespace ffglqs;

namespace
{
// Same order as PATTERNS in moire_studio.py: the shader switches on this index.
const std::vector< ParamOption::Option > kPatterns = {
	{ "Parallel lines", 0 }, { "Wavy lines", 1 }, { "Concentric circles", 2 }, { "Zone plate", 3 },
	{ "Radial lines", 4 }, { "Spiral", 5 }, { "Log spiral", 6 }, { "Polar grid", 7 },
	{ "Square grid", 8 }, { "Triangle grid", 9 }, { "Checkerboard", 10 }, { "Dot grid (square)", 11 },
	{ "Dot grid (hex)", 12 }, { "Concentric squares", 13 }, { "Concentric diamonds", 14 },
	{ "Concentric hexagons", 15 }, { "Hyperbolic (x*y)", 16 },
};
const int kCircles = 2;

// Same order as the MIX_ constants in MoireSynth.frag.
const std::vector< ParamOption::Option > kMixes = {
	{ "Over", 0 }, { "Multiply", 1 }, { "Difference", 2 }, { "Moire (beat only)", 3 },
	{ "Phase shift (B moves A)", 4 }, { "Warp (B bends A)", 5 }, { "A only", 6 }, { "B only", 7 },
};
const int kDifference = 2;

const double kPi = 3.14159265358979;

// A rate (Spin, Drift...) and the position it has moved to. The rate glides towards
// its parameter's value, so a change, even a reversal, carries momentum instead of
// snapping; and since only the rate changes, the picture never jumps.
struct Motion
{
	double rate     = 0.0;
	double position = 0.0;

	void Step( double target, double glide, double units, double wrap )
	{
		rate += ( target - rate ) * glide;
		position = std::fmod( position + rate * units, wrap );
	}
};

// A value eased towards its parameter (k: how much of the gap to close this frame).
struct Smooth
{
	double value = 0.0;
	bool started = false;

	double Step( double target, double k )
	{
		value   = started ? value + ( target - value ) * k : target;
		started = true;
		return value;
	}
};

// A choice (one or two values that change together, e.g. pattern and count) morphing
// from what was on screen to the newest value. t runs 0..1 over the morph time.
template< size_t N >
struct Morph
{
	using Values = std::array< float, N >;
	Values from{}, to{};
	double t     = 1.0;
	bool started = false;

	void Step( const Values& target, double units, double duration )
	{
		if( !started )
		{
			from = to = target;
			started   = true;
		}
		if( t >= 1.0 && target != to )        // a change during a morph waits for it to finish
		{
			from = to;
			to   = target;
			t    = 0.0;
		}
		if( t < 1.0 )
			t = duration > 0.0 ? std::min( 1.0, t + units / duration ) : 1.0;
		if( t >= 1.0 )
			from = to;
	}

	float Eased() const { return t >= 1.0 ? 0.0f : (float)( t * t * ( 3.0 - 2.0 * t ) ); }
};
}

class MoireSynth : public Source
{
public:
	MoireSynth()
	{
		SetFragmentShader( kMoireSynthFrag );
		AddCarrier( "a", "Carrier A", kCircles, 0.0f, 0.0f, a );
		AddCarrier( "b", "Carrier B", kCircles, 0.1f, 0.2f, b );

		mode = ParamOption::Create( "mix_mode", kMixes, kDifference );
		Add( mode, "Mode", "Mix" );
		depth = ParamRange::Create( "mix_depth", 0.5f, { 0.0f, 1.0f } );
		Add( depth, "Depth (shift/warp)", "Mix" );

		slew = ParamRange::Create( "motion_slew", 0.5f, { 0.0f, 5.0f } );
		Add( slew, "Glide (s)", "Motion" );
		sync = ParamOption::Create( "motion_sync", { { "Per second", 0 }, { "Per beat", 1 } } );
		Add( sync, "Rates", "Motion" );
		morphTime = ParamRange::Create( "motion_morph", 1.0f, { 0.0f, 8.0f } );
		Add( morphTime, "Morph time", "Motion" );
		smoothing = ParamRange::Create( "motion_smooth", 0.15f, { 0.0f, 2.0f } );
		Add( smoothing, "Smoothing (s)", "Motion" );

		style = ParamOption::Create( "look_style", { { "Solid", 0 }, { "Outline", 1 }, { "Glow", 2 }, { "Neon", 3 } } );
		Add( style, "Style", "Look" );
		soft = ParamRange::Create( "look_soft", 0.0f, { 0.0f, 1.0f } );
		Add( soft, "Softness", "Look" );
		palette = ParamOption::Create( "look_palette", { { "Solid colour", 0 }, { "Rainbow", 1 }, { "Thin film", 2 },
														 { "Fire", 3 }, { "Ice", 4 }, { "Tinted", 5 } } );
		Add( palette, "Palette", "Look" );
		cycles = ParamRange::CreateInteger( "look_cycles", 1, { 0, 8 } );
		Add( cycles, "Colour cycles", "Look" );
		colorDrift = ParamRange::Create( "look_drift", 0.0f, { -2.0f, 2.0f } );
		Add( colorDrift, "Colour drift", "Look" );
		// Colour as three params the quickstart would send as one vec3 (white by default). Only
		// the Solid colour and Tinted palettes use it, so the labels say so.
		color[ 0 ] = Param::Create( "look_color", FF_TYPE_RED, 1.0f );
		color[ 1 ] = Param::Create( "look_color_green", FF_TYPE_GREEN, 1.0f );
		color[ 2 ] = Param::Create( "look_color_blue", FF_TYPE_BLUE, 1.0f );
		Add( color[ 0 ], "Look Color red (Solid, Tinted)", "Look" );
		Add( color[ 1 ], "Look Color green (Solid, Tinted)", "Look" );
		Add( color[ 2 ], "Look Color blue (Solid, Tinted)", "Look" );
		background = ParamOption::Create( "look_bg", { { "Transparent", 0 }, { "Black", 1 }, { "White", 2 } } );
		Add( background, "Background", "Look" );

		// Added later, so they go last (Resolume still shows them in their carrier's group):
		// saved compositions keep every earlier index.
		AddZoomAndCurl( "a", "Carrier A", a );
		AddZoomAndCurl( "b", "Carrier B", b );
	}

	void Update() override
	{
		// The first frame's deltaTime is the time since the clip was loaded: don't let it,
		// or a hitch, throw the pattern forward.
		double dt    = std::min( std::max( (double)deltaTime, 0.0 ), 0.1 );
		double glide = Approach( slew->GetValue(), dt );
		double k     = Approach( smoothing->GetValue(), dt );
		double beats = Beats( dt );       // every frame, so switching to per-beat never jumps
		double units = sync->GetValue() > 0.5f ? beats : dt;
		double morph = morphTime->GetValue();

		for( Carrier* c : { &a, &b } )
		{
			const std::string& p = c->prefix;
			// count only matters to radial lines, spirals and the polar grid: elsewhere a count
			// change isn't a change (and mustn't hold up the next pattern change)
			float pattern = c->pattern->GetValue();
			float count   = UsesCount( pattern ) ? c->count->GetValue() : 0.0f;
			c->shape.Step( { pattern, count }, units, morph );
			Send( p + "_pat0", c->shape.from[ 0 ] );
			Send( p + "_pat1", c->shape.to[ 0 ] );
			Send( p + "_n0", c->shape.from[ 1 ] );
			Send( p + "_n1", c->shape.to[ 1 ] );
			Send( p + "_t", c->shape.Eased() );

			// spacing eases in log space, so zooming feels even at any size
			double size = std::exp( c->size.Step( std::log( c->spacing->GetValue() ), k ) );
			Send( p + "_size", size );
			Send( p + "_line", c->line.Step( c->weight->GetValue(), k ) );
			Send( p + "_scale", std::exp( c->zoomed.Step( std::log( c->zoom->GetValue() ), k ) ) );
			double reach = Curl::Reach( c->curl->GetValue(), pattern, size, c->count->GetValue(),
										(double)std::max( currentViewport.width, currentViewport.height ) );
			Send( p + "_bend", c->bend.Step( c->curl->GetValue(), c->spin->GetValue(), dt ) * reach );
			shader.Set( ( p + "_pos" ).c_str(), (float)c->x.Step( c->offsetX->GetValue(), k ),
						(float)c->y.Step( c->offsetY->GetValue(), k ) );

			// angle eases the short way round (a wrap from 180 to -180 is no change)
			double gap = std::remainder( c->angle->GetValue() - c->turned.value, 360.0 );
			c->turned.Step( c->turned.value + gap, k );
			// a following spiral's reversal eases its spin too (Curl::Speed), before the glide
			c->spun.Step( c->bend.Speed( c->curl->GetValue(), pattern, c->spin->GetValue() ), glide, units, 360.0 );
			c->flowed.Step( c->drift->GetValue(), glide, units, 1.0 );
			Send( p + "_turn", ( c->turned.value + c->spun.position ) * kPi / 180.0 );
			Send( p + "_flow", c->flowed.position );
		}

		mixMode.Step( { mode->GetValue() }, units, morph );
		SendMorph( "mode", mixMode );
		lineStyle.Step( { style->GetValue() }, units, morph );
		SendMorph( "style", lineStyle );
		float pal = palette->GetValue();
		colors.Step( { pal, pal > 0.5f ? cycles->GetValue() : 0.0f }, units, morph );   // solid ignores cycles
		Send( "pal0", colors.from[ 0 ] );
		Send( "pal1", colors.to[ 0 ] );
		Send( "cyc0", colors.from[ 1 ] );
		Send( "cyc1", colors.to[ 1 ] );
		Send( "pal_t", colors.Eased() );
		backdrop.Step( { background->GetValue() }, units, morph );
		SendMorph( "bg", backdrop );

		Send( "depth", depthNow.Step( depth->GetValue(), k ) );
		Send( "soft", softNow.Step( soft->GetValue(), k ) );
		shader.Set( "tint", (float)tint[ 0 ].Step( color[ 0 ]->GetValue(), k ),
					(float)tint[ 1 ].Step( color[ 1 ]->GetValue(), k ),
					(float)tint[ 2 ].Step( color[ 2 ]->GetValue(), k ) );
		colored.Step( colorDrift->GetValue(), glide, units, 1.0 );
		Send( "color_flow", colored.position );
	}

private:
	struct Carrier
	{
		std::string prefix;
		std::shared_ptr< ParamOption > pattern;
		std::shared_ptr< ParamRange > spacing, weight, count, spin, angle, drift, offsetX, offsetY, zoom;
		std::shared_ptr< ParamOption > curl;
		Morph< 2 > shape;                 // pattern, count
		Smooth size, line, x, y, turned, zoomed;
		Motion spun, flowed;
		Curl bend;
	};

	void AddCarrier( const std::string& p, const char* group, int pattern, float x, float drift, Carrier& c )
	{
		c.prefix  = p;
		c.pattern = ParamOption::Create( p + "_pattern", kPatterns, pattern );
		Add( c.pattern, "Pattern", group );
		c.spacing = ParamRange::Create( p + "_spacing", 40.0f, { 6.0f, 600.0f } );
		Add( c.spacing, "Spacing (px)", group );
		c.weight = ParamRange::Create( p + "_weight", 0.5f, { 0.05f, 0.95f } );
		Add( c.weight, "Line weight", group );
		c.count = ParamRange::CreateInteger( p + "_count", 36, { 1, 180 } );
		Add( c.count, "Count (rays/arms)", group );
		c.spin = ParamRange::Create( p + "_spin", 0.0f, { -90.0f, 90.0f } );
		Add( c.spin, "Spin (deg)", group );
		c.angle = ParamRange::Create( p + "_angle", 0.0f, { -180.0f, 180.0f } );
		Add( c.angle, "Angle", group );
		c.drift = ParamRange::Create( p + "_drift", drift, { -4.0f, 4.0f } );
		Add( c.drift, "Drift (lines)", group );
		c.offsetX = ParamRange::Create( p + "_x", x, { -1.0f, 1.0f } );
		Add( c.offsetX, "Offset X", group );
		c.offsetY = ParamRange::Create( p + "_y", 0.0f, { -1.0f, 1.0f } );
		Add( c.offsetY, "Offset Y", group );
	}

	void AddZoomAndCurl( const std::string& p, const char* group, Carrier& c )
	{
		c.zoom = ParamRange::Create( p + "_zoom", 1.0f, { 0.1f, 10.0f } );
		Add( c.zoom, "Zoom", group );
		c.curl = ParamOption::Create( p + "_curl", kCurls, 0 );
		Add( c.curl, "Spiral curl", group );
	}

	template< typename P >
	void Add( std::shared_ptr< P > param, const char* displayName, const char* group )
	{
		unsigned int index = (unsigned int)params.size();
		AddParam( param );
		if( displayName )
			SetParamDisplayName( index, displayName, false );
		SetParamGroup( index, group );
	}

	static bool UsesCount( float pattern )
	{
		int p = (int)( pattern + 0.5f );
		return p >= 4 && p <= 7;          // radial, spiral, log spiral, polar grid
	}

	void Send( const std::string& name, double value ) { shader.Set( name.c_str(), (float)value ); }

	void SendMorph( const std::string& name, const Morph< 1 >& m )
	{
		Send( name + "0", m.from[ 0 ] );
		Send( name + "1", m.to[ 0 ] );
		Send( name + "_t", m.Eased() );
	}

	// How much of the gap to close in dt for an ease of `seconds` (0: all of it).
	static double Approach( double seconds, double dt ) { return seconds > 0.0 ? 1.0 - std::exp( -dt / seconds ) : 1.0; }

	// Beats since the last frame, from the host's bar phase (4 beats a bar), so rates
	// "per beat" follow Resolume's tempo, tap and nudge. Hosts that send no beat info
	// (bar phase never moves), and jumps such as a resync, fall back to the BPM.
	double Beats( double dt )
	{
		double fromBpm = dt * bpm / 60.0;
		double d       = barPhase - lastBar;
		lastBar        = barPhase;
		if( d < -0.5 )
			d += 1.0;                     // into the next bar
		if( d != 0.0 )
			hostClock = true;
		if( !hostClock || d < 0.0 || d > 0.5 )
			return fromBpm;
		return d * 4.0;
	}

	Carrier a, b;
	Morph< 1 > mixMode, lineStyle, backdrop;
	Morph< 2 > colors;                    // palette, colour cycles
	Smooth depthNow, softNow, tint[ 3 ];
	Motion colored;
	std::shared_ptr< ParamOption > mode, sync, style, palette, background;
	std::shared_ptr< ParamRange > depth, slew, morphTime, smoothing, soft, cycles, colorDrift;
	std::shared_ptr< Param > color[ 3 ];
	double lastBar = 0.0;
	bool hostClock = false;
};

static PluginInstance plugin = Source::CreatePlugin< MoireSynth >( {
	"MMSS",       // unique 4-character plugin ID
	"Moire Synth" // name shown in Resolume's Sources list (max 16 characters)
} );
